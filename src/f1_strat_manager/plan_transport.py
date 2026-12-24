"""Stream one Responses request for an explicitly selected ChatGPT plan."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from jsonschema import Draft202012Validator, SchemaError, ValidationError
from referencing import Registry
from referencing.exceptions import Unresolvable

from .chatgpt_auth import auth_for
from .chatgpt_responses import (
    _CALL_ID,
    _NAMESPACE,
    ChatGPTProbeCancelled,
    ChatGPTResponsesError,
    _check_cancelled,
    _json_object,
    _known_error_code,
    _list_visible_models,
    _require_success,
    _sse_events,
    _transport_error,
)
from .plan_selection import PlanSelection

_STREAM_FAILURES = {"response.failed", "response.incomplete", "response.error", "error"}
_NO_ARGUMENTS = {"type": "object", "properties": {}, "additionalProperties": False}


@dataclass(frozen=True)
class PlanCall:
    """A validated local function request. The transport never executes it."""

    name: str
    arguments: dict[str, object]
    call_id: str
    namespace: str


@dataclass(frozen=True)
class PlanResult:
    """Validated terminal text, calls and Responses items for explicit replay."""

    text: str
    calls: tuple[PlanCall, ...]
    output: list[dict]


def run_plan_response(
    selection: PlanSelection,
    *,
    instructions: str,
    input_items: list[dict],
    tools: list[dict] | None = None,
    text_format: dict | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    on_text: Callable[[str], None] | None = None,
) -> PlanResult:
    """Run one request with a fresh catalog check for the same selected account.

    ``on_text`` receives provisional SSE deltas. Only a returned result can be
    committed. For a tool follow-up, append ``result.output`` and a
    ``function_call_output`` per call to the original input, then call again
    with the same selection. Cancellation is cooperative during HTTP reads.
    """
    _check_cancelled(is_cancelled)
    if not isinstance(selection, PlanSelection) or not isinstance(instructions, str):
        raise ValueError("An explicit ChatGPT plan selection and text instructions are required")
    replayed_calls = _validate_input(input_items)
    tool_schemas = _tool_schemas(tools)
    text_schema = _text_schema(text_format)
    payload: dict[str, object] = {
        "model": selection.model,
        "store": False,
        "stream": True,
        "instructions": instructions,
        "input": input_items,
        "include": ["reasoning.encrypted_content"],
    }
    if selection.effort is not None:
        payload["reasoning"] = {"effort": selection.effort}
    if tools:
        payload["tools"] = [
            {
                "type": "namespace",
                "name": _NAMESPACE,
                "description": "Local F1 StratLab functions.",
                "tools": tools,
            }
        ]
        payload["parallel_tool_calls"] = False
    if text_format is not None:
        payload["text"] = {"format": text_format}

    try:
        body = _encode_json(payload)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("ChatGPT plan request must be valid JSON") from None
    _check_cancelled(is_cancelled)
    try:
        with auth_for(selection.connection_id).client() as client:
            _check_cancelled(is_cancelled)
            visible_models = _list_visible_models(client)
            _check_cancelled(is_cancelled)
            chosen = next(
                (model for model in visible_models if model.slug == selection.model), None
            )
            if chosen is None:
                raise ChatGPTResponsesError(
                    "Selected slug is absent from the visible ChatGPT model catalog"
                )
            if selection.effort and chosen.efforts and selection.effort not in chosen.efforts:
                raise ChatGPTResponsesError("The chosen model does not support this effort")
            with client.stream(
                "POST",
                "/v1/responses",
                headers={"Accept": "text/event-stream", "Content-Type": "application/json"},
                content=body,
            ) as response:
                _check_cancelled(is_cancelled)
                _require_success(response)
                terminal = _read_terminal(response, is_cancelled, on_text)
                result = _validate_terminal(terminal, tool_schemas, text_schema, replayed_calls)
                _check_cancelled(is_cancelled)
                return result
    except httpx.RequestError as exc:
        _check_cancelled(is_cancelled)
        raise _transport_error(exc) from None


def _validate_input(input_items: list[dict]) -> set[str]:
    if not isinstance(input_items, list):
        raise ValueError("ChatGPT plan input must be an explicit list of Responses items")
    seen_calls: set[str] = set()
    awaiting_output: set[str] = set()
    for item in input_items:
        if not isinstance(item, dict):
            raise ValueError("Invalid ChatGPT plan input item")
        item_type = item.get("type", "message")
        if item_type == "function_call":
            call = _parse_call(item)
            _register_call(call.call_id, seen_calls)
            awaiting_output.add(call.call_id)
        elif item_type == "function_call_output":
            call_id = item.get("call_id")
            if not isinstance(call_id, str) or call_id not in awaiting_output:
                raise ValueError("Tool output must reference an earlier explicit call exactly once")
            if not isinstance(item.get("output"), (str, list)):
                raise ValueError("Invalid ChatGPT plan tool output")
            awaiting_output.remove(call_id)
        elif item_type == "message":
            if item.get("role") not in ("user", "assistant", "developer"):
                raise ValueError(
                    "ChatGPT plan messages require a user, assistant or developer role"
                )
        elif item_type != "reasoning":
            raise ValueError("Unsupported ChatGPT plan input item type")
    if awaiting_output:
        raise ValueError("Replayed ChatGPT plan calls require explicit tool outputs")
    return seen_calls


def _tool_schemas(tools: list[dict] | None) -> dict[str, Draft202012Validator]:
    if tools is None:
        return {}
    if not isinstance(tools, list):
        raise ValueError("ChatGPT plan tools must be a list of flat Responses functions")
    schemas = {}
    for tool in tools:
        if (
            not isinstance(tool, dict)
            or tool.get("type") != "function"
            or tool.keys() - {"type", "name", "description", "parameters", "strict"}
        ):
            raise ValueError("ChatGPT plan tools must be flat Responses function definitions")
        name = tool.get("name")
        if not _valid_name(name) or name in schemas:
            raise ValueError("ChatGPT plan functions need valid, unique names")
        strict = tool.get("strict")
        if strict is not None and not isinstance(strict, bool):
            raise ValueError("ChatGPT plan function strict must be a boolean")
        description = tool.get("description")
        if description is not None and not isinstance(description, str):
            raise ValueError("ChatGPT plan function description must be text")
        parameters = tool.get("parameters")
        schemas[name] = _object_schema(_NO_ARGUMENTS if parameters is None else parameters)
    return schemas


def _text_schema(text_format: dict | None) -> Draft202012Validator | None:
    if text_format is None:
        return None
    if (
        not isinstance(text_format, dict)
        or text_format.get("type") != "json_schema"
        or text_format.get("strict") is not True
        or not _valid_name(text_format.get("name"))
        or text_format.keys() - {"type", "name", "description", "strict", "schema"}
    ):
        raise ValueError("ChatGPT plan structured text requires a strict Responses JSON schema")
    return _object_schema(text_format.get("schema"))


def _valid_name(name: object) -> bool:
    return isinstance(name, str) and len(name) <= 64 and _CALL_ID.fullmatch(name) is not None


def _object_schema(schema: object) -> Draft202012Validator:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("ChatGPT plan schemas require an object at the root")
    try:
        Draft202012Validator.check_schema(schema)
    except (SchemaError, RecursionError):
        raise ValueError("Invalid ChatGPT plan JSON schema") from None
    # The registry resolves local references and has no remote retrieval hook.
    return Draft202012Validator(schema, registry=Registry())


def _read_terminal(
    response: httpx.Response,
    is_cancelled: Callable[[], bool] | None,
    on_text: Callable[[str], None] | None,
) -> object:
    for event_type, event in _sse_events(response, is_cancelled):
        if event_type == "response.completed":
            return event.get("response")
        if event_type in _STREAM_FAILURES:
            code = _known_error_code(event.get("response")) or _known_error_code(event)
            raise ChatGPTResponsesError(
                f"ChatGPT Responses stream reported {event_type}", error_code=code
            )
        if event_type in {"response.cancelled", "response.canceled"}:
            raise ChatGPTProbeCancelled("ChatGPT Responses stream reported cancellation")
        if event_type in {"response.refusal.delta", "response.refusal.done"}:
            raise ChatGPTResponsesError("ChatGPT Responses returned a refusal")
        if event_type == "response.output_text.delta":
            delta = event.get("delta")
            if not isinstance(delta, str):
                raise ChatGPTResponsesError("Invalid ChatGPT Responses text delta")
            if on_text is not None:
                on_text(delta)
        _check_cancelled(is_cancelled)
    _check_cancelled(is_cancelled)
    raise ChatGPTResponsesError("ChatGPT Responses stream ended before response.completed")


def _validate_terminal(
    terminal: object,
    tool_schemas: dict[str, Draft202012Validator],
    text_schema: Draft202012Validator | None,
    replayed_calls: set[str],
) -> PlanResult:
    if not isinstance(terminal, dict) or terminal.get("status") != "completed":
        raise ChatGPTResponsesError(
            "ChatGPT Responses terminal status is not completed",
            error_code=_known_error_code(terminal),
        )
    if terminal.get("error") is not None or terminal.get("incomplete_details") is not None:
        raise ChatGPTResponsesError(
            "ChatGPT Responses terminal output reports a failure",
            error_code=_known_error_code(terminal),
        )
    output = terminal.get("output")
    if not isinstance(output, list):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses output")
    _require_replayable_json(output)
    calls: list[PlanCall] = []
    text_parts: list[str] = []
    for item in output:
        if not isinstance(item, dict) or item.get("status", "completed") not in (None, "completed"):
            raise ChatGPTResponsesError("Invalid or unfinished ChatGPT Responses output item")
        item_type = item.get("type")
        if item_type == "message":
            text_parts.extend(_message_text(item))
        elif item_type == "function_call":
            if calls:
                raise ChatGPTResponsesError("ChatGPT Responses returned multiple function calls")
            call = _parse_call(item)
            schema = tool_schemas.get(call.name)
            if schema is None:
                raise ChatGPTResponsesError("ChatGPT Responses requested an unlisted function")
            _register_call(call.call_id, replayed_calls)
            _validate_schema(call.arguments, schema, "ChatGPT function arguments")
            calls.append(call)
        elif item_type != "reasoning":
            raise ChatGPTResponsesError("Unexpected ChatGPT Responses output item type")

    result_text = "".join(text_parts)
    if not result_text.strip() and not calls:
        raise ChatGPTResponsesError("ChatGPT Responses returned no usable output")
    if text_parts and text_schema is not None:
        structured = _json_object(result_text, "Invalid ChatGPT Responses structured JSON")
        _validate_schema(structured, text_schema, "ChatGPT structured text")
    return PlanResult(result_text, tuple(calls), output)


def _message_text(item: dict) -> list[str]:
    if item.get("status") != "completed":
        raise ChatGPTResponsesError("Unfinished ChatGPT Responses assistant message")
    content = item.get("content")
    if item.get("role") != "assistant" or not isinstance(content, list) or not content:
        raise ChatGPTResponsesError("Invalid ChatGPT Responses assistant message")
    parts = []
    for part in content:
        if not isinstance(part, dict) or part.get("type") != "output_text":
            raise ChatGPTResponsesError("Expected text in ChatGPT Responses assistant message")
        value = part.get("text")
        if not isinstance(value, str):
            raise ChatGPTResponsesError("Invalid ChatGPT Responses assistant text")
        parts.append(value)
    return parts


def _parse_call(item: dict) -> PlanCall:
    name = item.get("name")
    if item.get("namespace") != _NAMESPACE or not _valid_name(name):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses function name or namespace")
    call_id = item.get("call_id")
    if not isinstance(call_id, str) or not _CALL_ID.fullmatch(call_id):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses function call_id")
    arguments = item.get("arguments")
    if not isinstance(arguments, str):
        raise ChatGPTResponsesError("Invalid ChatGPT Responses function arguments")
    parsed = _json_object(arguments, "Invalid ChatGPT Responses function arguments")
    _require_replayable_json(parsed)
    return PlanCall(name, parsed, call_id, _NAMESPACE)


def _register_call(call_id: str, seen_calls: set[str]) -> None:
    if call_id in seen_calls:
        raise ChatGPTResponsesError("Repeated ChatGPT Responses function call_id")
    seen_calls.add(call_id)


def _require_replayable_json(value: object) -> None:
    try:
        _encode_json(value)
    except (TypeError, ValueError, RecursionError):
        raise ChatGPTResponsesError("ChatGPT Responses returned invalid replay JSON") from None


def _encode_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _validate_schema(value: dict, schema: Draft202012Validator, label: str) -> None:
    _require_replayable_json(value)
    try:
        schema.validate(value)
    except (ValidationError, Unresolvable, RecursionError):
        raise ChatGPTResponsesError(f"{label} did not match its schema") from None
