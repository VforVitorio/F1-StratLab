"""Verify the plan request boundary with a guarded client and synthetic streams."""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator
from threading import Event

import httpx
import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from src.f1_strat_manager import plan_transport
from src.f1_strat_manager.chatgpt_auth import ChatGPTAuthError, PlanAuth
from src.f1_strat_manager.chatgpt_responses import ChatGPTProbeCancelled, ChatGPTResponsesError
from src.f1_strat_manager.plan_model import PlanChatModel
from src.f1_strat_manager.plan_selection import PlanSelection

_SELECTION = PlanSelection("a" * 64, "fixture-model")
_INPUT = [{"role": "user", "content": "Check the pit window"}]
_SCHEMA = {
    "type": "object",
    "properties": {"lap": {"type": "integer"}},
    "required": ["lap"],
    "additionalProperties": False,
}
_TOOLS = [{"type": "function", "name": "pit_window", "parameters": _SCHEMA, "strict": False}]
_FORMAT = {"type": "json_schema", "name": "decision", "strict": True, "schema": _SCHEMA}
_VISIBLE = {"slug": _SELECTION.model, "display_name": "Fixture", "visibility": "list"}


def _event(event_type: str, **fields: object) -> bytes:
    return f"data: {json.dumps({'type': event_type, **fields})}\n\n".encode()


def _completed(*items: dict, **fields: object) -> bytes:
    return _event("response.completed", response={"status": "completed", "output": items, **fields})


def _message(value: str = '{"lap":4}', **changes: object) -> dict:
    return {
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": value}],
        **changes,
    }


def _call(**changes: object) -> dict:
    return {
        "type": "function_call",
        "namespace": "f1_stratlab",
        "name": "pit_window",
        "status": "completed",
        "call_id": "call_1",
        "arguments": '{"lap":4}',
        **changes,
    }


class _Stream(httpx.SyncByteStream):
    """Track whether cancellation and terminal events close the stream."""

    def __init__(self, chunks: Iterator[bytes]) -> None:
        self.chunks = chunks
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        yield from self.chunks

    def close(self) -> None:
        self.closed = True


def _sse(
    body: bytes | _Stream, *, content_type: str | None = "text/event-stream"
) -> httpx.Response:
    if isinstance(body, bytes):
        body = _Stream(iter([body]))
    headers = {"Content-Type": content_type} if content_type is not None else {}
    return httpx.Response(200, headers=headers, stream=body)


def _catalog(*models: dict) -> httpx.Response:
    return httpx.Response(200, json={"models": models})


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch):
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("A plan request escaped the synthetic transport")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-decoy")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api-key-route.invalid/v1")
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "b" * 64)
    monkeypatch.setenv("F1_CHATGPT_MODEL", "environment-model")
    selections = []
    requests = []

    def install(*replies: httpx.Response, grant_denied: bool = False, on_catalog=None) -> None:
        responses = iter(replies)

        def auth_for(connection_id: str):
            selections.append(connection_id)
            assert connection_id == _SELECTION.connection_id

            def authorize() -> str:
                if grant_denied:
                    raise ChatGPTAuthError("Selected grant denied")
                return "fixture-plan"

            def dispatch(request: httpx.Request) -> httpx.Response:
                assert request.headers["authorization"] == "Bearer fixture-plan"
                assert (request.method, str(request.url)) in {
                    ("GET", "https://api.openai.com/v1/models"),
                    ("POST", "https://api.openai.com/v1/responses"),
                }
                requests.append(request)
                if request.method == "GET" and on_catalog is not None:
                    on_catalog()
                response = next(responses, None)
                if response is None:
                    pytest.fail("Unexpected plan request")
                return response

            auth = PlanAuth(authorize)
            return _MockAccount(auth, httpx.MockTransport(dispatch))

        monkeypatch.setattr(plan_transport, "auth_for", auth_for)

    return install, selections, requests


class _MockAccount:
    """Provide the real guarded client with an in-memory wire."""

    def __init__(self, auth: PlanAuth, transport: httpx.MockTransport) -> None:
        self.auth = auth
        self.transport = transport

    def client(self) -> httpx.Client:
        return self.auth.client(transport=self.transport)


def _run(*, input_items: list[dict] | None = None, **options):
    return plan_transport.run_plan_response(
        _SELECTION,
        instructions="Use the local pit window.",
        input_items=_INPUT if input_items is None else input_items,
        **options,
    )


def test_namespaced_call_and_explicit_replay_keep_the_same_selection(wire):
    install, selections, requests = wire
    reasoning = {
        "type": "reasoning",
        "id": "rs_fixture",
        "summary": [],
        "encrypted_content": "test",
    }
    call = _call(id="fc_fixture")
    provisional = []
    first = _event("response.output_text.delta", delta="Checking") + _completed(reasoning, call)
    final = _event("response.output_text.delta", delta="provisional") + _completed(_message())
    install(_catalog(_VISIBLE), _sse(first), _catalog(_VISIBLE), _sse(final))

    result = _run(tools=_TOOLS, on_text=provisional.append)
    assert result.text == ""
    assert provisional == ["Checking"]
    assert result.calls == (
        plan_transport.PlanCall("pit_window", {"lap": 4}, "call_1", "f1_stratlab"),
    )
    assert result.output == [reasoning, call]
    tool_output = {
        "type": "function_call_output",
        "call_id": result.calls[0].call_id,
        "output": "Open",
    }
    history = [*_INPUT, *result.output, tool_output]
    assert _run(input_items=history, text_format=_FORMAT).text == '{"lap":4}'

    assert selections == [_SELECTION.connection_id] * 2
    assert [(r.method, r.url.path) for r in requests] == [
        ("GET", "/v1/models"),
        ("POST", "/v1/responses"),
        ("GET", "/v1/models"),
        ("POST", "/v1/responses"),
    ]
    first_payload, followup = (json.loads(requests[i].content) for i in (1, 3))
    namespace = first_payload.pop("tools")[0]
    assert namespace == {
        "type": "namespace",
        "name": "f1_stratlab",
        "description": "Local F1 StratLab functions.",
        "tools": _TOOLS,
    }
    assert first_payload == {
        "model": _SELECTION.model,
        "instructions": "Use the local pit window.",
        "input": _INPUT,
        "store": False,
        "stream": True,
        "include": ["reasoning.encrypted_content"],
        "parallel_tool_calls": False,
    }
    assert followup["input"] == history
    assert followup["text"] == {"format": _FORMAT}
    assert "previous_response_id" not in followup


def test_langchain_round_trip_preserves_namespace_and_call_id(wire):
    install, _, requests = wire
    install(
        _catalog(_VISIBLE),
        _sse(_completed(_call())),
        _catalog(_VISIBLE),
        _sse(_completed(_message())),
    )

    def pit_window(lap: int) -> str:
        """Check the pit window for a lap."""
        pytest.fail("The transport must never execute the tool")

    model = PlanChatModel(selection=_SELECTION).bind_tools([pit_window])
    prompt = HumanMessage(content="Check lap 4")
    reply = model.invoke([prompt])
    assert reply.tool_calls[0]["id"] == "call_1"
    assert reply.tool_calls[0]["args"] == {"lap": 4}
    answer = model.invoke([prompt, reply, ToolMessage(content="Open", tool_call_id="call_1")])
    assert answer.text == '{"lap":4}'
    replayed_call, tool_output = json.loads(requests[-1].content)["input"][-2:]
    assert replayed_call["namespace"] == "f1_stratlab"
    assert replayed_call["call_id"] == tool_output["call_id"] == "call_1"


@pytest.mark.parametrize(
    ("options", "error"),
    [
        ({"tools": [{"type": "web_search"}]}, "flat Responses function"),
        ({"tools": [_TOOLS[0], _TOOLS[0]]}, "valid, unique names"),
        ({"tools": [{**_TOOLS[0], "strict": "false"}]}, "strict must be a boolean"),
        ({"input_items": [_call()]}, "require explicit tool outputs"),
        ({"input_items": [{"role": "user", "content": object()}]}, "valid JSON"),
    ],
)
def test_invalid_request_stops_before_account_access(wire, options, error):
    install, selections, requests = wire
    install()
    with pytest.raises((ChatGPTResponsesError, ValueError), match=error):
        _run(**options)
    assert selections == requests == []


@pytest.mark.parametrize(
    ("output", "error"),
    [
        ([_call(namespace="other")], "name or namespace"),
        ([_call(name="unknown")], "unlisted function"),
        ([_call(arguments='{"lap":4,"lap":5}')], "Invalid.*arguments"),
        ([_call(arguments='{"lap":"4"}')], "did not match its schema"),
        ([_call(call_id="call 1")], "Invalid.*call_id"),
        ([_call(status="in_progress")], "unfinished"),
        ([_message(status=None)], "Unfinished"),
        ([_call(), _call(call_id="call_2")], "multiple function calls"),
        ([{"type": "web_search_call"}], "Unexpected"),
    ],
)
def test_terminal_output_exposes_only_permitted_completed_calls(wire, output, error):
    install, _, requests = wire
    install(_catalog(_VISIBLE), _sse(_completed(*output)))
    with pytest.raises(ChatGPTResponsesError, match=error):
        _run(tools=_TOOLS)
    assert len(requests) == 2


def test_terminal_call_cannot_reuse_an_id_from_history(wire):
    install, _, _ = wire
    install(_catalog(_VISIBLE), _sse(_completed(_call())))
    history = [
        *_INPUT,
        _call(),
        {"type": "function_call_output", "call_id": "call_1", "output": "Open"},
    ]
    with pytest.raises(ChatGPTResponsesError, match="Repeated.*call_id"):
        _run(input_items=history, tools=_TOOLS)


_QUOTA = "subscription_sharing_usage_limit_exceeded"


def test_stream_can_complete_without_content_type(wire):
    install, _, _ = wire
    install(_catalog(_VISIBLE), _sse(_completed(_message()), content_type=None))

    assert _run().text == '{"lap":4}'


@pytest.mark.parametrize("content_type", ["text/plain", ""])
def test_stream_rejects_explicit_non_sse_content_type(wire, content_type):
    install, _, _ = wire
    install(_catalog(_VISIBLE), _sse(_completed(_message()), content_type=content_type))

    with pytest.raises(ChatGPTResponsesError, match="Expected a ChatGPT Responses SSE stream"):
        _run()


@pytest.mark.parametrize("content_type", ["text/event-stream", None])
@pytest.mark.parametrize(
    ("ending", "match", "code"),
    [
        (b"", "ended before response.completed", None),
        (_completed(_message())[:-1], "ended before response.completed", None),
        (
            _event("response.failed", response={"error": {"code": _QUOTA, "message": "opaque"}}),
            "response.failed",
            _QUOTA,
        ),
        (_event("response.incomplete"), "response.incomplete", None),
        (_event("error", code="unknown-opaque-code"), "reported error", None),
        (_event("response.refusal.done"), "returned a refusal", None),
        (b"data: {invalid}\n\n", "Invalid JSON", None),
        (_completed(_message(), status="incomplete"), "status is not completed", None),
        (
            _completed(_message(), incomplete_details={"reason": "content_filter"}),
            "reports a failure",
            None,
        ),
        (_completed(_message('{"lap":"4"}')), "did not match its schema", None),
    ],
)
def test_stream_failure_discards_partial_output_and_never_retries(
    wire, ending, match, code, content_type
):
    install, selections, requests = wire
    delta = _event("response.output_text.delta", delta='{"lap":4}')
    stream = _Stream(iter([delta, ending]))
    provisional = []
    install(_catalog(_VISIBLE), _sse(stream, content_type=content_type))
    with pytest.raises(ChatGPTResponsesError, match=match) as failure:
        _run(text_format=_FORMAT, on_text=provisional.append)
    assert failure.value.error_code == code
    assert "opaque" not in str(failure.value)
    assert provisional == ['{"lap":4}']
    assert stream.closed
    assert selections == [_SELECTION.connection_id]
    assert [r.method for r in requests] == ["GET", "POST"]


def test_disconnect_after_delta_closes_the_stream_without_retry(wire):
    install, selections, requests = wire

    def chunks() -> Iterator[bytes]:
        yield _event("response.output_text.delta", delta="draft")
        raise httpx.ReadTimeout("opaque upstream details")

    stream = _Stream(chunks())
    install(_catalog(_VISIBLE), _sse(stream))
    with pytest.raises(ChatGPTResponsesError, match="timed out") as failure:
        _run()
    assert "opaque" not in str(failure.value)
    assert stream.closed
    assert selections == [_SELECTION.connection_id]
    assert [r.method for r in requests] == ["GET", "POST"]


def test_http_quota_error_preserves_status_and_stops(wire):
    install, selections, requests = wire
    install(_catalog(_VISIBLE), httpx.Response(429, json={"error": {"code": _QUOTA}}))
    with pytest.raises(ChatGPTResponsesError, match="HTTP 429") as failure:
        _run()
    assert failure.value.status_code == 429
    assert failure.value.error_code == _QUOTA
    assert selections == [_SELECTION.connection_id]
    assert [r.method for r in requests] == ["GET", "POST"]


def test_revoked_grant_cannot_dispatch_or_fallback(wire):
    install, selections, requests = wire
    install(grant_denied=True)
    with pytest.raises(ChatGPTAuthError, match="Selected grant denied"):
        _run()
    assert selections == [_SELECTION.connection_id]
    assert requests == []


def test_model_catalog_is_fresh_and_hidden_or_other_slugs_cannot_replace_selection(wire):
    install, selections, requests = wire
    changed = _catalog({**_VISIBLE, "visibility": "hidden"}, {**_VISIBLE, "slug": "other-model"})
    install(_catalog(_VISIBLE), _sse(_completed(_message())), changed)
    assert _run().text == '{"lap":4}'
    with pytest.raises(ChatGPTResponsesError, match="absent from the visible"):
        _run()
    assert selections == [_SELECTION.connection_id] * 2
    assert [r.method for r in requests] == ["GET", "POST", "GET"]


@pytest.mark.parametrize("stage", ["before_auth", "catalog", "delta", "server"])
def test_cancellation_stops_before_the_next_operation(wire, stage):
    install, selections, requests = wire
    cancelled = Event()

    def chunks() -> Iterator[bytes]:
        if stage == "server":
            yield _event("response.cancelled")
        else:
            yield _event("response.output_text.delta", delta="draft")
        pytest.fail("Read from the stream after cancellation")

    stream = _Stream(chunks())
    install(
        _catalog(_VISIBLE), _sse(stream), on_catalog=cancelled.set if stage == "catalog" else None
    )
    if stage == "before_auth":
        cancelled.set()

    def on_text(_: str) -> None:
        cancelled.set()

    with pytest.raises(ChatGPTProbeCancelled):
        _run(is_cancelled=cancelled.is_set, on_text=on_text)
    expected_methods = {
        "before_auth": [],
        "catalog": ["GET"],
        "delta": ["GET", "POST"],
        "server": ["GET", "POST"],
    }
    assert [r.method for r in requests] == expected_methods[stage]
    assert selections == ([] if stage == "before_auth" else [_SELECTION.connection_id])
    assert stream.closed == (stage in {"delta", "server"})
