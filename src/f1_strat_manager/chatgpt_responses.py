"""Direct SIWC model discovery and an isolated, single-request Responses probe."""

from __future__ import annotations

import json
import re
from codecs import getincrementaldecoder
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import httpx

from .chatgpt_auth import PlanAuth

_NAMESPACE = "f1_stratlab"
_TOOL_NAME = "feasibility_probe"
_CALL_ID = re.compile(r"[A-Za-z0-9_-]+")
_SSE_NEWLINE = re.compile(r"\r\n|\r|\n")
_ERROR_CODES = frozenset(
    {
        "chatpass_v2_invalid_authorization_context",
        "chatpass_v2_scope_not_authorized",
        "insufficient_quota",
        "rate_limit_exceeded",
        "subscription_sharing_invalid_user",
        "subscription_sharing_route_not_supported",
        "subscription_sharing_unsupported_capability",
        "subscription_sharing_usage_limit_exceeded",
        "subscription_sharing_usage_unavailable",
        "subscription_sharing_user_not_eligible",
        "subscription_sharing_user_unavailable",
    }
)


class ChatGPTResponsesError(RuntimeError):
    """A redacted failure from the SIWC HTTP or streaming path."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message if error_code is None else f"{message} ({error_code})")
        self.status_code = status_code
        self.error_code = error_code


class ChatGPTProbeCancelled(ChatGPTResponsesError):
    """The caller stopped the probe before accepting a result."""


@dataclass(frozen=True)
class VisibleModel:
    """An account model to display and its slug to send in a request."""

    slug: str
    display_name: str
    efforts: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProbeToolCall:
    """The validated inert call, which takes no arguments."""

    namespace: str
    name: str
    call_id: str


@dataclass(frozen=True)
class ProbeResult:
    """Validated terminal output from one probe request."""

    structured_reply: bool
    tool_call: ProbeToolCall | None


class ChatGPTResponses:
    """Use the guarded client for one selected ChatGPT connection.

    Obtain ``auth`` from ``auth_for(connection_id)``. The OAuth layer checks the
    granted scope and attaches the bearer only inside its guarded client.
    """

    def __init__(
        self,
        auth: PlanAuth,
        *,
        transport: httpx.MockTransport | None = None,
    ) -> None:
        self._auth = auth
        self._transport = transport

    def list_visible_models(self) -> list[VisibleModel]:
        """Return this account's models marked for display in server order."""
        try:
            with self._auth.client(transport=self._transport) as client:
                return _list_visible_models(client)
        except httpx.RequestError as exc:
            raise _transport_error(exc) from None

    def probe(self, model: str, *, is_cancelled: Callable[[], bool] | None = None) -> ProbeResult:
        """Probe a model listed in a fresh catalog from the selected account.

        Cancellation is cooperative. A pending socket read is bounded by the
        HTTPX read timeout. The response is closed on return or interruption.
        """
        if not isinstance(model, str) or not model.strip():
            raise ValueError("A ChatGPT model slug is required")
        _check_cancelled(is_cancelled)
        try:
            with self._auth.client(transport=self._transport) as client:
                _check_cancelled(is_cancelled)
                visible_models = _list_visible_models(client)
                _check_cancelled(is_cancelled)
                if not any(model == visible_model.slug for visible_model in visible_models):
                    raise ChatGPTResponsesError(
                        "Selected slug is absent from the visible ChatGPT model catalog"
                    )
                with client.stream(
                    "POST",
                    "/v1/responses",
                    headers={"Accept": "text/event-stream"},
                    json=_probe_payload(model),
                ) as response:
                    _check_cancelled(is_cancelled)
                    _require_success(response)
                    result = _completed_result(response, is_cancelled)
                    _check_cancelled(is_cancelled)
                    return result
        except httpx.RequestError as exc:
            _check_cancelled(is_cancelled)
            raise _transport_error(exc) from None


def _list_visible_models(client: httpx.Client) -> list[VisibleModel]:
    response = client.get("/v1/models", headers={"Accept": "application/json"})
    _require_success(response)
    catalog = _json_object(response.content, "Invalid ChatGPT model catalog JSON")
    models = catalog.get("models")
    if not isinstance(models, list):
        raise ChatGPTResponsesError("Invalid ChatGPT model catalog")

    visible = []
    for model in models:
        if not isinstance(model, dict):
            raise ChatGPTResponsesError("Invalid ChatGPT model catalog entry")
        if model.get("visibility") != "list":
            continue
        slug = model.get("slug")
        display_name = model.get("display_name")
        if not isinstance(slug, str) or not slug.strip():
            raise ChatGPTResponsesError("Invalid visible ChatGPT model slug")
        if not isinstance(display_name, str) or not display_name.strip():
            raise ChatGPTResponsesError("Invalid visible ChatGPT model display name")
        levels = model.get("supported_reasoning_levels") or []
        if not isinstance(levels, list):
            raise ChatGPTResponsesError("Invalid reasoning levels in model catalog")
        efforts = tuple(
            level["effort"]
            for level in levels
            if isinstance(level, dict)
            and isinstance(level.get("effort"), str)
            and re.fullmatch(r"[a-z]{1,16}", level["effort"])
        )
        visible.append(VisibleModel(slug, display_name, efforts))
    return visible


def _probe_payload(model: str) -> dict[str, object]:
    return {
        "model": model,
        "store": False,
        "stream": True,
        "instructions": "This is a connectivity check. Use only the supplied inert function.",
        "input": [
            {
                "role": "user",
                "content": (
                    "Call the feasibility_probe function once with empty arguments. "
                    'If returning a text reply, return {"ok":true}.'
                ),
            }
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "feasibility_probe_result",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {"ok": {"type": "boolean", "enum": [True]}},
                    "required": ["ok"],
                    "additionalProperties": False,
                },
            }
        },
        "tools": [
            {
                "type": "namespace",
                "name": _NAMESPACE,
                "description": "Inert F1 StratLab feasibility checks.",
                "tools": [
                    {
                        "type": "function",
                        "name": _TOOL_NAME,
                        "description": "Check that the model can request a local function.",
                        "strict": True,
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            "required": [],
                            "additionalProperties": False,
                        },
                    }
                ],
            }
        ],
        "parallel_tool_calls": False,
    }


def _check_cancelled(is_cancelled: Callable[[], bool] | None) -> None:
    if is_cancelled is not None and is_cancelled():
        raise ChatGPTProbeCancelled("ChatGPT Responses probe cancelled")


def _transport_error(exc: httpx.RequestError) -> ChatGPTResponsesError:
    if isinstance(exc, httpx.TimeoutException):
        return ChatGPTResponsesError("ChatGPT HTTP request timed out")
    return ChatGPTResponsesError("ChatGPT HTTP transport failed")


def _known_error_code(container: object) -> str | None:
    if isinstance(container, dict):
        error = container.get("error")
        if isinstance(error, dict):
            container = error
        code = container.get("code")
        if isinstance(code, str) and code in _ERROR_CODES:
            return code
    return None


def _require_success(response: httpx.Response) -> None:
    if response.is_success:
        return

    code = None
    if response.is_error:
        try:
            response.read()
            code = _known_error_code(response.json())
        except (ValueError, RecursionError, httpx.RequestError):
            pass  # Keep the HTTP status even when the error body is unavailable.
    raise ChatGPTResponsesError(
        f"ChatGPT request returned HTTP {response.status_code}",
        status_code=response.status_code,
        error_code=code,
    )


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant {value}")


def _unique_json_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    members: dict[str, object] = {}
    for key, value in pairs:
        if key in members:
            raise ValueError("Duplicate JSON member")
        members[key] = value
    return members


def _json_object(value: str | bytes, message: str) -> dict[str, object]:
    try:
        obj = json.loads(
            value, parse_constant=_reject_json_constant, object_pairs_hook=_unique_json_members
        )
    except (ValueError, RecursionError):
        raise ChatGPTResponsesError(message) from None
    if not isinstance(obj, dict):
        raise ChatGPTResponsesError(message)
    return obj


def _sse_lines(response: httpx.Response, is_cancelled: Callable[[], bool] | None) -> Iterator[str]:
    decoder = getincrementaldecoder("utf-8-sig")()
    pending = ""
    previous_cr = False
    try:
        for chunk in response.iter_bytes():
            _check_cancelled(is_cancelled)
            text = decoder.decode(chunk)
            if not text:
                continue
            if previous_cr:
                text = text.removeprefix("\n")
            previous_cr = text.endswith("\r")
            lines = _SSE_NEWLINE.split(pending + text)
            pending = lines.pop()
            yield from lines
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        raise ChatGPTResponsesError("Invalid UTF-8 in ChatGPT Responses stream") from None


def _sse_events(
    response: httpx.Response, is_cancelled: Callable[[], bool] | None
) -> Iterator[tuple[str, dict[str, object]]]:
    # Successful Responses streams may omit Content-Type.
    content_type = response.headers.get("content-type")
    if content_type is not None:
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type != "text/event-stream":
            raise ChatGPTResponsesError("Expected a ChatGPT Responses SSE stream")

    event_name = ""
    data: list[str] = []
    for line in _sse_lines(response, is_cancelled):
        _check_cancelled(is_cancelled)
        if not line:
            if data:
                event = _json_object("\n".join(data), "Invalid JSON in ChatGPT Responses stream")
                event_type = event.get("type")
                if not isinstance(event_type, str) or not event_type:
                    raise ChatGPTResponsesError("Missing ChatGPT Responses event type")
                if event_name and event_name != event_type:
                    raise ChatGPTResponsesError("Conflicting ChatGPT Responses event types")
                yield event_type, event
            event_name = ""
            data.clear()
            continue

        field, _, value = line.partition(":")
        if field == "data":
            data.append(value.removeprefix(" "))
        elif field == "event":
            event_name = value.removeprefix(" ")


def _completed_result(
    response: httpx.Response, is_cancelled: Callable[[], bool] | None
) -> ProbeResult:
    for event_type, event in _sse_events(response, is_cancelled):
        if event_type == "response.completed":
            return _validate_output(event.get("response"))
        if event_type in {"response.cancelled", "response.canceled"}:
            raise ChatGPTProbeCancelled("ChatGPT Responses stream reported cancellation")
        if event_type in {"response.failed", "response.incomplete", "response.error", "error"}:
            code = _known_error_code(event.get("response", event))
            raise ChatGPTResponsesError(
                f"ChatGPT Responses stream reported {event_type}", error_code=code
            )
    _check_cancelled(is_cancelled)
    raise ChatGPTResponsesError("ChatGPT Responses stream ended before response.completed")


def _validate_output(response: object) -> ProbeResult:
    if not isinstance(response, dict) or response.get("status") != "completed":
        raise ChatGPTResponsesError("ChatGPT Responses terminal status is not completed")
    if response.get("error") is not None or response.get("incomplete_details") is not None:
        raise ChatGPTResponsesError("ChatGPT Responses terminal output reports a failure")
    output = response.get("output")
    if not isinstance(output, list):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses output")

    structured_reply = False
    tool_call = None
    for item in output:
        if not isinstance(item, dict):
            raise ChatGPTResponsesError("Invalid ChatGPT Responses output item")
        item_type = item.get("type")
        if item_type == "reasoning":
            continue
        if item.get("status", "completed") != "completed":
            raise ChatGPTResponsesError("ChatGPT Responses output item is not completed")
        if item_type == "message" and not structured_reply:
            _validate_message(item)
            structured_reply = True
        elif item_type == "function_call" and tool_call is None:
            tool_call = _validate_tool_call(item)
        else:
            raise ChatGPTResponsesError("Unexpected or repeated ChatGPT Responses output item")

    if not structured_reply and tool_call is None:
        raise ChatGPTResponsesError("ChatGPT Responses probe returned no usable output")
    return ProbeResult(structured_reply, tool_call)


def _validate_message(item: dict[str, object]) -> None:
    content = item.get("content")
    if item.get("role") != "assistant" or not isinstance(content, list) or len(content) != 1:
        raise ChatGPTResponsesError("Invalid ChatGPT Responses probe message")
    part = content[0]
    if not isinstance(part, dict) or part.get("type") != "output_text":
        raise ChatGPTResponsesError("Expected structured text in ChatGPT Responses probe message")
    text = part.get("text")
    if not isinstance(text, str):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses probe text")
    payload = _json_object(text, "Invalid JSON in ChatGPT Responses probe message")
    if payload.keys() != {"ok"} or payload["ok"] is not True:
        raise ChatGPTResponsesError("ChatGPT Responses probe message did not match its schema")


def _validate_tool_call(item: dict[str, object]) -> ProbeToolCall:
    if item.get("namespace") != _NAMESPACE or item.get("name") != _TOOL_NAME:
        raise ChatGPTResponsesError("Unexpected ChatGPT Responses probe function")
    call_id = item.get("call_id")
    if not isinstance(call_id, str) or not _CALL_ID.fullmatch(call_id):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses probe call_id")
    arguments = item.get("arguments")
    if not isinstance(arguments, str):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses probe arguments")
    if _json_object(arguments, "Invalid JSON in ChatGPT Responses probe arguments"):
        raise ChatGPTResponsesError("ChatGPT Responses probe function takes no arguments")
    return ProbeToolCall(_NAMESPACE, _TOOL_NAME, call_id)
