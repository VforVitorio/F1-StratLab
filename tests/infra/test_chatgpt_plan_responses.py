"""Exercise the isolated SIWC HTTP contract without credentials or network access."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable, Iterator
from threading import Event

import httpx
import pytest

from src.f1_strat_manager.chatgpt_auth import ChatGPTAuth, ChatGPTAuthError, PlanAuth
from src.f1_strat_manager.chatgpt_responses import (
    ChatGPTProbeCancelled,
    ChatGPTResponses,
    ChatGPTResponsesError,
    ProbeResult,
    ProbeToolCall,
    VisibleModel,
)

_TOKEN = "dummy-siwc-token"
_DECOY = "dummy-api-key-must-never-be-used"
_MODEL = "account-model"
_MODELS_URL = "https://api.openai.com/v1/models"
_RESPONSES_URL = "https://api.openai.com/v1/responses"
_SSE = {"Content-Type": "text/event-stream; charset=utf-8"}


def _catalog(*models: dict[str, str]) -> httpx.Response:
    return httpx.Response(200, json={"models": list(models)})


def _visible_catalog(_: httpx.Request) -> httpx.Response:
    return _catalog({"visibility": "list", "slug": _MODEL, "display_name": "Account model"})


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network access in the SIWC feasibility tests")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setenv("OPENAI_API_KEY", _DECOY)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api-key-route.invalid/v1")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")


@pytest.fixture
def account_client():
    requests: list[httpx.Request] = []

    def build(
        reply: Callable[[httpx.Request], httpx.Response] | None = None,
        auth: PlanAuth | None = None,
        *,
        catalog: Callable[[httpx.Request], httpx.Response] = _visible_catalog,
    ) -> ChatGPTResponses:
        def capture(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            assert request.headers["authorization"] == f"Bearer {_TOKEN}"
            assert _DECOY.encode() not in request.content
            if request.method == "GET":
                assert str(request.url) == _MODELS_URL
                return catalog(request)
            assert (request.method, str(request.url)) == ("POST", _RESPONSES_URL)
            if reply is None:
                pytest.fail("Unexpected Responses POST")
            return reply(request)

        return ChatGPTResponses(
            auth if auth is not None else PlanAuth(lambda: _TOKEN),
            transport=httpx.MockTransport(capture),
        )

    return build, requests


def _event(event_type: str, **fields: object) -> bytes:
    payload = json.dumps({"type": event_type, **fields})
    return f"event: {event_type}\ndata: {payload}\n\n".encode()


def _completed(*output: object, status: str = "completed") -> bytes:
    return _event("response.completed", response={"status": status, "output": output})


def _message(text: str = '{"ok":true}') -> dict[str, object]:
    return {
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text}],
    }


def _tool_call(**changes: object) -> dict[str, object]:
    return {
        "type": "function_call",
        "status": "completed",
        "namespace": "f1_stratlab",
        "name": "feasibility_probe",
        "id": "fc_output_item",
        "call_id": "call_inert_probe",
        "arguments": "{}",
        **changes,
    }


class _Stream(httpx.SyncByteStream):
    def __init__(self, chunks: Iterator[bytes]) -> None:
        self.chunks = chunks
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        yield from self.chunks

    def close(self) -> None:
        self.closed = True


def test_catalog_is_account_specific_and_keeps_server_order(account_client, monkeypatch):
    build, requests = account_client
    oauth = ChatGPTAuth()
    auth_calls = []

    def access_token(connection_id: str) -> str:
        auth_calls.append(connection_id)
        return _TOKEN

    monkeypatch.setattr(oauth, "_access_token", access_token)
    replies = iter(
        [
            {
                "models": [
                    {"visibility": "list", "slug": "z-model", "display_name": "Modelo Z"},
                    {"visibility": "hidden", "slug": "private"},
                    {"visibility": "list", "slug": "a-model", "display_name": "Modelo A"},
                ]
            },
            {"models": []},
        ]
    )
    client = build(
        auth=oauth.auth_for("account-a"), catalog=lambda _: httpx.Response(200, json=next(replies))
    )

    assert client.list_visible_models() == [
        VisibleModel("z-model", "Modelo Z"),
        VisibleModel("a-model", "Modelo A"),
    ]
    assert client.list_visible_models() == []
    assert auth_calls == ["account-a", "account-a"]
    assert [(request.method, str(request.url)) for request in requests] == [
        ("GET", _MODELS_URL),
        ("GET", _MODELS_URL),
    ]


def test_guarded_client_rejects_path_escapes_before_accessing_bearer():
    def access_token() -> str:
        pytest.fail("Out-of-scope requests must not access the bearer")

    def respond(_: httpx.Request) -> httpx.Response:
        pytest.fail("Out-of-scope requests must not reach the transport")

    auth = PlanAuth(access_token)
    with auth.client(transport=httpx.MockTransport(respond)) as guarded:
        assert guarded.trust_env is False
        assert guarded.follow_redirects is False
        for verb, target in (
            ("GET", "https://other.invalid/v1/models"),
            ("GET", "/v1/models/../other"),
            ("GET", "/v1/%6dodels"),
            ("GET", "/v1/models?escape=1"),
            ("POST", "/v1/models"),
            ("GET", "/v1/responses"),
        ):
            with pytest.raises(ChatGPTAuthError, match="outside"):
                guarded.request(verb, target)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"data":[{"id":"api-key-catalog"}]}',
        b'{"models":{}}',
        b'{"models":[null]}',
        b'{"models":[{"visibility":"list","slug":"model"}]}',
        b'{"models":[{"visibility":"list","slug":" ","display_name":"Model"}]}',
        b'{"models":[{"visibility":"list","slug":"account-model","display_name":"Account model"},null]}',
    ],
)
@pytest.mark.parametrize("probe", [False, True])
def test_invalid_catalog_fails_closed(account_client, body, probe):
    build, requests = account_client
    client = build(catalog=lambda _: httpx.Response(200, content=body))
    with pytest.raises(ChatGPTResponsesError, match="model"):
        if probe:
            client.probe(_MODEL)
        else:
            client.list_visible_models()
    assert [request.method for request in requests] == ["GET"]


@pytest.mark.parametrize(
    "models",
    [
        (),
        ({"visibility": "hidden", "slug": _MODEL, "display_name": "Account model"},),
        ({"visibility": "list", "slug": "other-model", "display_name": _MODEL},),
        ({"visibility": "list", "slug": _MODEL.upper(), "display_name": "Account model"},),
    ],
    ids=["empty", "hidden", "unknown", "case-mismatch"],
)
def test_probe_rejects_models_outside_the_visible_catalog(account_client, models):
    build, requests = account_client
    client = build(catalog=lambda _: _catalog(*models))

    with pytest.raises(ChatGPTResponsesError, match="visible ChatGPT model catalog"):
        client.probe(_MODEL)

    assert [request.method for request in requests] == ["GET"]


def test_probe_fetches_a_fresh_catalog_each_time(account_client):
    build, requests = account_client
    catalogs = iter((_visible_catalog, lambda _: _catalog()))
    client = build(
        lambda _: httpx.Response(200, headers=_SSE, content=_completed(_message())),
        catalog=lambda request: next(catalogs)(request),
    )

    assert client.probe(_MODEL) == ProbeResult(structured_reply=True, tool_call=None)
    with pytest.raises(ChatGPTResponsesError, match="visible ChatGPT model catalog"):
        client.probe(_MODEL)

    assert [request.method for request in requests] == ["GET", "POST", "GET"]


def test_probe_keeps_catalog_and_responses_on_the_selected_connection(monkeypatch):
    oauth = ChatGPTAuth()
    monkeypatch.setattr(oauth, "_access_token", lambda connection_id: f"dummy-{connection_id}")
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        bearer = request.headers["authorization"]
        requests.append((request.method, str(request.url), bearer))
        if request.method == "GET":
            return _visible_catalog(request) if bearer == "Bearer dummy-account-a" else _catalog()
        return httpx.Response(200, headers=_SSE, content=_completed(_message()))

    transport = httpx.MockTransport(respond)
    account_a = ChatGPTResponses(oauth.auth_for("account-a"), transport=transport)
    account_b = ChatGPTResponses(oauth.auth_for("account-b"), transport=transport)

    assert account_a.probe(_MODEL) == ProbeResult(structured_reply=True, tool_call=None)
    with pytest.raises(ChatGPTResponsesError, match="visible ChatGPT model catalog"):
        account_b.probe(_MODEL)

    assert requests == [
        ("GET", _MODELS_URL, "Bearer dummy-account-a"),
        ("POST", _RESPONSES_URL, "Bearer dummy-account-a"),
        ("GET", _MODELS_URL, "Bearer dummy-account-b"),
    ]


def test_probe_wire_payload_and_terminal_tool_call(account_client):
    build, requests = account_client

    def chunks() -> Iterator[bytes]:
        yield b"\xef\xbb"
        yield b"\xbf: heartbeat\r"
        yield b"\n\r\n"
        yield _event("response.output_item.added", item=_tool_call(status="in_progress"))
        terminal = _completed({"type": "reasoning"}, _tool_call())
        yield terminal.replace(b'"response": ', b'\r\ndata: "response": ', 1).replace(
            b"\n\n", b"\r\n\r\n"
        )
        pytest.fail("The probe read beyond its terminal event")

    stream = _Stream(chunks())
    client = build(lambda _: httpx.Response(200, headers=_SSE, stream=stream))

    assert client.probe(_MODEL) == ProbeResult(
        structured_reply=False,
        tool_call=ProbeToolCall("f1_stratlab", "feasibility_probe", "call_inert_probe"),
    )
    assert stream.closed
    catalog_request, request = requests
    assert (catalog_request.method, str(catalog_request.url)) == ("GET", _MODELS_URL)
    assert catalog_request.headers["accept"] == "application/json"
    assert (request.method, str(request.url)) == ("POST", _RESPONSES_URL)
    assert request.headers["accept"] == "text/event-stream"
    payload = json.loads(request.content)
    assert set(payload) == {
        "model",
        "store",
        "stream",
        "instructions",
        "input",
        "text",
        "tools",
        "parallel_tool_calls",
    }
    assert payload["model"] == _MODEL
    assert payload["store"] is False
    assert payload["stream"] is True
    assert isinstance(payload["instructions"], str) and payload["instructions"]
    assert isinstance(payload["input"], list)
    assert [item["role"] for item in payload["input"]] == ["user"]
    assert payload["parallel_tool_calls"] is False
    output_format = payload["text"]["format"]
    assert output_format["type"] == "json_schema"
    assert output_format["strict"] is True
    assert output_format["schema"]["additionalProperties"] is False
    (namespace,) = payload["tools"]
    assert (namespace["type"], namespace["name"]) == ("namespace", "f1_stratlab")
    (tool,) = namespace["tools"]
    assert (tool["type"], tool["name"], tool["strict"]) == ("function", "feasibility_probe", True)
    assert tool["parameters"]["properties"] == {}
    assert tool["parameters"]["additionalProperties"] is False


@pytest.mark.parametrize("headers", [_SSE, {}])
def test_structured_text_is_read_from_completed_output(account_client, headers):
    build, _ = account_client
    body = _event("response.output_text.delta", delta="partial text")
    body += _completed(_message())
    client = build(lambda _: httpx.Response(200, headers=headers, content=body))
    assert client.probe(_MODEL) == ProbeResult(structured_reply=True, tool_call=None)


def test_sse_keeps_a_blank_line_after_a_fragmented_crlf(account_client):
    build, _ = account_client
    terminal = _completed(_message()).rstrip(b"\n")
    stream = _Stream(iter((terminal + b"\r", b"\n", b"\n")))
    client = build(lambda _: httpx.Response(200, headers=_SSE, stream=stream))

    assert client.probe(_MODEL) == ProbeResult(structured_reply=True, tool_call=None)
    assert stream.closed


@pytest.mark.parametrize("stage", ["standalone_catalog", "probe_catalog", "responses"])
@pytest.mark.parametrize("location", ["https://other.invalid/collect", "/v1/other", "/v1/models"])
def test_redirect_does_not_forward_bearer(account_client, stage, location):
    build, requests = account_client

    def redirect(_: httpx.Request) -> httpx.Response:
        return httpx.Response(307, headers={"Location": location})

    client = build(redirect) if stage == "responses" else build(catalog=redirect)

    with pytest.raises(ChatGPTAuthError, match="redirect") as caught:
        if stage == "standalone_catalog":
            client.list_visible_models()
        else:
            client.probe(_MODEL)

    assert [request.method for request in requests] == (
        ["GET", "POST"] if stage == "responses" else ["GET"]
    )
    assert all("authorization" not in request.headers for request in requests)
    assert _TOKEN not in str(caught.value)
    assert _DECOY not in str(caught.value)


@pytest.mark.parametrize("stage", ["standalone_catalog", "probe_catalog", "responses"])
@pytest.mark.parametrize(
    ("status", "code", "expected_code"),
    [
        (
            400,
            "subscription_sharing_unsupported_capability",
            "subscription_sharing_unsupported_capability",
        ),
        (401, None, None),
        (403, "subscription_sharing_user_not_eligible", "subscription_sharing_user_not_eligible"),
        (404, None, None),
        (429, "rate_limit_exceeded", "rate_limit_exceeded"),
        (
            429,
            "subscription_sharing_usage_limit_exceeded",
            "subscription_sharing_usage_limit_exceeded",
        ),
        (500, _TOKEN, None),
        (503, "subscription_sharing_usage_unavailable", "subscription_sharing_usage_unavailable"),
    ],
)
def test_http_errors_preserve_status_without_retrying(
    account_client, stage, status, code, expected_code
):
    build, requests = account_client
    body = {"detail": _TOKEN} if code is None else {"error": {"code": code, "message": _TOKEN}}

    def fail(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    client = build(fail) if stage == "responses" else build(catalog=fail)

    with pytest.raises(ChatGPTResponsesError, match=f"HTTP {status}") as caught:
        if stage == "standalone_catalog":
            client.list_visible_models()
        else:
            client.probe(_MODEL)
    assert caught.value.status_code == status
    assert caught.value.error_code == expected_code
    assert _TOKEN not in str(caught.value)
    assert _DECOY not in str(caught.value)
    assert [request.method for request in requests] == (
        ["GET", "POST"] if stage == "responses" else ["GET"]
    )


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx.ConnectError, "transport failed"),
        (httpx.ReadTimeout, "timed out"),
        (httpx.RemoteProtocolError, "transport failed"),
    ],
)
@pytest.mark.parametrize("stage", ["catalog", "responses"])
def test_transport_errors_are_redacted_and_not_retried(account_client, failure, message, stage):
    build, requests = account_client

    def fail(request: httpx.Request) -> httpx.Response:
        raise failure(_TOKEN, request=request)

    client = build(catalog=fail) if stage == "catalog" else build(fail)
    with pytest.raises(ChatGPTResponsesError, match=message) as caught:
        client.probe(_MODEL)
    assert caught.value.__suppress_context__
    assert _TOKEN not in str(caught.value)
    assert [request.method for request in requests] == (
        ["GET"] if stage == "catalog" else ["GET", "POST"]
    )


def test_disconnect_after_partial_output_closes_stream_without_retry(account_client):
    build, requests = account_client

    def chunks() -> Iterator[bytes]:
        yield _event("response.output_item.done", item=_tool_call())
        raise httpx.RemoteProtocolError("Connection closed mid-response")

    stream = _Stream(chunks())
    client = build(lambda _: httpx.Response(200, headers=_SSE, stream=stream))
    with pytest.raises(ChatGPTResponsesError, match="transport failed"):
        client.probe(_MODEL)
    assert stream.closed
    assert [request.method for request in requests] == ["GET", "POST"]


def test_oauth_layer_denial_never_uses_decoy(account_client):
    build, requests = account_client

    def deny() -> str:
        raise ChatGPTAuthError("Missing chatgpt.tokens.use.direct grant")

    client = build(lambda _: pytest.fail("Unexpected model request"), PlanAuth(deny))
    with pytest.raises(ChatGPTAuthError, match="grant"):
        client.probe(_MODEL)
    assert requests == []


def test_non_sse_response_cannot_complete_probe(account_client):
    build, requests = account_client
    client = build(
        lambda _: httpx.Response(
            200, headers={"Content-Type": "application/json"}, content=_completed(_message())
        )
    )
    with pytest.raises(ChatGPTResponsesError, match="SSE stream"):
        client.probe(_MODEL)
    assert [request.method for request in requests] == ["GET", "POST"]


@pytest.mark.parametrize("headers", [_SSE, {}])
@pytest.mark.parametrize(
    ("body", "message"),
    [
        (_event("response.failed", response={"status": "failed"}), "response.failed"),
        (_event("response.incomplete", response={"status": "incomplete"}), "response.incomplete"),
        (_event("response.cancelled"), "cancellation"),
        (_event("response.canceled"), "cancellation"),
        (_event("error", message=_TOKEN), "reported error"),
        (b"data: not json\n\n", "Invalid JSON"),
        (b"data: null\n\n", "Invalid JSON"),
        (b'data: {"type":"ignored","value":NaN}\n\n', "Invalid JSON"),
        (b'data: {"type":"ignored","type":"response.completed"}\n\n', "Invalid JSON"),
        (b'data: {"type":"ignored","value":"\xff"}\n\n', "Invalid UTF-8"),
        (b'data: {"status":"completed"}\n\n', "Missing .* event type"),
        (b'event: response.failed\ndata: {"type":"response.completed"}\n\n', "Conflicting"),
        (_completed(_message()).rstrip(b"\n") + b"\n", "before response.completed"),
        (_event("response.output_item.done", item=_tool_call()), "before response.completed"),
        (b"", "before response.completed"),
        (b"data: [DONE]\n\n", "Invalid JSON"),
        (_completed(_message(), status="in_progress"), "terminal status"),
        (_completed(_message(), status="cancelled"), "terminal status"),
        (
            _event(
                "response.completed",
                response={"status": "completed", "output": [_message()], "error": {"code": _TOKEN}},
            ),
            "terminal output reports a failure",
        ),
        (_event("response.completed", response={"status": "completed"}), "Invalid .* output"),
        (_completed(), "no usable output"),
        (_completed(_message('{"ok":1}')), "match its schema"),
        (_completed(_message('{"ok":true,"extra":null}')), "match its schema"),
    ],
)
def test_unusable_sse_stream_discards_partial_output(account_client, body, message, headers):
    build, requests = account_client
    partial = _event("response.output_text.delta", delta='{"ok":true}')
    stream = _Stream(iter((partial, body)))
    client = build(lambda _: httpx.Response(200, headers=headers, stream=stream))
    with pytest.raises(ChatGPTResponsesError, match=message) as caught:
        client.probe(_MODEL)
    assert _TOKEN not in str(caught.value)
    assert stream.closed
    assert [request.method for request in requests] == ["GET", "POST"]


def test_usage_limit_after_stream_opens_stops_probe(account_client):
    build, requests = account_client
    code = "subscription_sharing_usage_limit_exceeded"
    body = _event("response.output_text.delta", delta="partial") + _event(
        "response.failed", response={"status": "failed", "error": {"code": code, "message": _TOKEN}}
    )
    client = build(lambda _: httpx.Response(200, headers=_SSE, content=body))
    with pytest.raises(ChatGPTResponsesError, match=code) as caught:
        client.probe(_MODEL)
    assert caught.value.error_code == code
    assert _TOKEN not in str(caught.value)
    assert [request.method for request in requests] == ["GET", "POST"]


@pytest.mark.parametrize(
    "output",
    [
        (_tool_call(namespace=None),),
        (_tool_call(namespace="other"),),
        (_tool_call(name="execute"),),
        (_tool_call(name="f1_stratlab.feasibility_probe"),),
        (_tool_call(call_id=None),),
        (_tool_call(call_id=""),),
        (_tool_call(call_id="call id"),),
        (_tool_call(arguments="{broken"),),
        (_tool_call(arguments={}),),
        (_tool_call(arguments="[]"),),
        (_tool_call(arguments='{"command":"run"}'),),
        (_tool_call(status="incomplete"),),
        (_tool_call(), _tool_call(call_id="call_other")),
        ({"type": "custom_tool_call", "name": "execute"},),
    ],
)
def test_invalid_or_extra_tools_fail_closed(account_client, output):
    build, requests = account_client
    client = build(lambda _: httpx.Response(200, headers=_SSE, content=_completed(*output)))
    with pytest.raises(ChatGPTResponsesError):
        client.probe(_MODEL)
    assert [request.method for request in requests] == ["GET", "POST"]


@pytest.mark.parametrize("slug", ["", " "])
def test_blank_slug_skips_http(account_client, slug):
    build, requests = account_client
    with pytest.raises(ValueError, match="slug is required"):
        build().probe(slug)
    assert requests == []


def test_cancellation_before_probe_skips_auth_and_http(account_client, monkeypatch):
    build, requests = account_client

    def open_client(**kwargs: object) -> httpx.Client:
        pytest.fail("A cancelled probe should not open a plan client")

    auth = PlanAuth(lambda: _TOKEN)
    monkeypatch.setattr(auth, "client", open_client)
    client = build(lambda _: pytest.fail("Unexpected model request"), auth)
    with pytest.raises(ChatGPTProbeCancelled):
        client.probe(_MODEL, is_cancelled=lambda: True)
    assert requests == []


def test_cancellation_during_catalog_lookup_skips_responses(account_client):
    build, requests = account_client
    stop = Event()

    def catalog(request: httpx.Request) -> httpx.Response:
        stop.set()
        return _visible_catalog(request)

    with pytest.raises(ChatGPTProbeCancelled):
        build(catalog=catalog).probe(_MODEL, is_cancelled=stop.is_set)
    assert [request.method for request in requests] == ["GET"]


def test_cancellation_during_stream_closes_it_and_discards_result(account_client):
    build, requests = account_client
    stop = Event()

    def chunks() -> Iterator[bytes]:
        yield _event("response.output_item.added", item=_tool_call())
        stop.set()
        yield _completed(_tool_call())

    stream = _Stream(chunks())
    client = build(lambda _: httpx.Response(200, headers=_SSE, stream=stream))
    with pytest.raises(ChatGPTProbeCancelled):
        client.probe(_MODEL, is_cancelled=stop.is_set)
    assert stream.closed
    assert [request.method for request in requests] == ["GET", "POST"]
