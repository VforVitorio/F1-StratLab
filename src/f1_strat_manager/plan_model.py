"""Adapt the selected ChatGPT plan transport to LangChain chat clients."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_core.tools import BaseTool, create_schema_from_function
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field, ValidationError, field_validator

from .plan_selection import PlanSelection, require_plan_selection
from .plan_transport import run_plan_response

_TOOL_NAMESPACES = "plan_tool_namespaces"


class PlanModelError(RuntimeError):
    """A chat message or result does not match the plan model contract."""


@dataclass(frozen=True)
class _BoundTool:
    definition: dict[str, Any]
    schema: type[BaseModel]


def _bind_tool(tool: Any) -> _BoundTool:
    if isinstance(tool, BaseTool):
        schema = tool.tool_call_schema
    elif isinstance(tool, type) and issubclass(tool, BaseModel):
        schema = tool
    elif callable(tool):
        schema = create_schema_from_function(tool.__name__, tool, include_injected=False)
    else:
        raise TypeError("ChatGPT plan tools require a Pydantic input schema.")
    if not isinstance(schema, type) or not issubclass(schema, BaseModel):
        raise TypeError("ChatGPT plan tools require a Pydantic input schema.")

    definition = {"type": "function", **convert_to_openai_tool(tool)["function"]}
    # Keep tool defaults optional on the wire and reject extras locally.
    definition["strict"] = False
    definition["parameters"] = {**definition["parameters"], "additionalProperties": False}
    if isinstance(tool, BaseTool):
        input_schema = tool.get_input_schema()
        if issubclass(input_schema, BaseModel) and input_schema.model_fields == schema.model_fields:
            schema = input_schema
    return _BoundTool(definition, schema)


def _strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Close Pydantic object schemas and require every field for Responses."""
    schema.pop("default", None)
    if schema.get("type") == "object":
        if schema.get("additionalProperties", False) is not False:
            raise TypeError("ChatGPT plan structured output requires fixed object fields.")
        properties = schema.get("properties", {})
        schema["additionalProperties"] = False
        schema["required"] = list(properties)
        for field in properties.values():
            _strict_schema(field)
    for definition in schema.get("$defs", {}).values():
        _strict_schema(definition)
    if isinstance(schema.get("items"), dict):
        _strict_schema(schema["items"])
    for variant in schema.get("anyOf", []):
        _strict_schema(variant)
    return schema


def _message_text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    if any(not isinstance(block, str) and block.get("type") != "text" for block in message.content):
        raise PlanModelError("ChatGPT plan chat accepts text messages only.")
    return message.text


def _arguments_json(arguments: dict[str, Any]) -> str:
    try:
        return json.dumps(arguments, allow_nan=False)
    except (TypeError, ValueError):
        pass
    raise PlanModelError("Invalid ChatGPT plan tool arguments.")


def _assistant_calls(message: AIMessage, used_ids: set[str]) -> list[dict[str, Any]]:
    if message.invalid_tool_calls:
        raise PlanModelError("Invalid ChatGPT plan tool call in history.")
    namespaces = message.additional_kwargs.get(_TOOL_NAMESPACES, {})
    items = []
    for call in message.tool_calls:
        call_id = call.get("id")
        if not call_id or call_id in used_ids:
            raise PlanModelError("Invalid or repeated ChatGPT plan tool call ID.")
        used_ids.add(call_id)
        item = {
            "type": "function_call",
            "name": call["name"],
            "call_id": call_id,
            "arguments": _arguments_json(call["args"]),
        }
        if namespaces.get(call_id):
            item["namespace"] = namespaces[call_id]
        items.append(item)
    return items


def _request_history(
    messages: list[BaseMessage],
) -> tuple[str, list[dict[str, Any]], set[str]]:
    instructions: list[str] = []
    items: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    pending_ids: set[str] = set()
    for message in messages:
        content = _message_text(message)
        if isinstance(message, SystemMessage):
            instructions.append(content)
        elif isinstance(message, HumanMessage):
            items.append({"role": "user", "content": content})
        elif isinstance(message, AIMessage):
            if content or not message.tool_calls:
                items.append({"role": "assistant", "content": content})
            calls = _assistant_calls(message, used_ids)
            pending_ids.update(call["call_id"] for call in calls)
            items.extend(calls)
        elif isinstance(message, ToolMessage):
            if message.tool_call_id not in pending_ids:
                raise PlanModelError("ChatGPT plan tool output has no pending call.")
            pending_ids.remove(message.tool_call_id)
            items.append(
                {"type": "function_call_output", "call_id": message.tool_call_id, "output": content}
            )
        else:
            raise PlanModelError("Unsupported ChatGPT plan message type.")
    if pending_ids:
        raise PlanModelError("ChatGPT plan history is missing a tool output.")
    return "\n\n".join(instructions), items, used_ids


def _validate_json(schema: type[BaseModel], value: str, message: str) -> BaseModel:
    try:
        return schema.model_validate_json(value, strict=True, extra="forbid")
    except ValidationError:
        pass
    raise PlanModelError(message)


class PlanChatModel(BaseChatModel):
    """Use a fixed non-secret selection for each LangChain client."""

    selection: PlanSelection = Field(frozen=True, repr=False, exclude=True)
    cache: bool = Field(default=False, frozen=True, exclude=True)

    @field_validator("cache", mode="before")
    @classmethod
    def _disable_cache(cls, value: object) -> bool:
        # A cached generation would skip the current account and grant checks.
        return False

    @property
    def _llm_type(self) -> str:
        return "chatgpt-plan"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model": self.selection.model}

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """Bind local Pydantic tools for automatic selection by the model."""
        if tool_choice not in (None, "auto") or kwargs:
            raise TypeError("ChatGPT plan supports automatic tool choice only.")
        bound_tools: dict[str, _BoundTool] = {}
        for tool in tools:
            binding = _bind_tool(tool)
            name = binding.definition["name"]
            if name in bound_tools:
                raise PlanModelError("Duplicate ChatGPT plan tool name.")
            bound_tools[name] = binding
        return self.bind(plan_tools=bound_tools)

    def with_structured_output(
        self,
        schema: dict[str, Any] | type,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, dict[str, Any] | BaseModel]:
        """Request a Responses JSON schema and return the validated Pydantic model."""
        method = kwargs.pop("method", None)
        if include_raw or method not in (None, "json_schema", "function_calling") or kwargs:
            raise TypeError("Unsupported ChatGPT plan structured output option.")
        if not isinstance(schema, type) or not issubclass(schema, BaseModel):
            raise TypeError("ChatGPT plan structured output requires a Pydantic model.")
        text_format = {
            "type": "json_schema",
            "name": schema.__name__,
            "schema": _strict_schema(schema.model_json_schema()),
            "strict": True,
        }

        def parse(message: AIMessage) -> BaseModel:
            return _validate_json(schema, message.text, "Invalid ChatGPT plan structured output.")

        return self.bind(text_format=text_format) | RunnableLambda(parse)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        *,
        plan_tools: dict[str, _BoundTool] | None = None,
        text_format: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if stop or kwargs:
            raise TypeError("Unsupported ChatGPT plan generation option.")
        instructions, input_items, used_ids = _request_history(messages)
        bound_tools = plan_tools or {}
        tools = [binding.definition for binding in bound_tools.values()]
        response = run_plan_response(
            self.selection,
            instructions=instructions,
            input_items=input_items,
            tools=tools or None,
            text_format=text_format,
        )
        calls: list[ToolCall] = []
        namespaces: dict[str, str] = {}
        for call in response.calls:
            binding = bound_tools.get(call.name)
            if binding is None:
                raise PlanModelError("Unbound ChatGPT plan tool call.")
            if not call.call_id or call.call_id in used_ids:
                raise PlanModelError("Invalid or repeated ChatGPT plan tool call ID.")
            _validate_json(
                binding.schema,
                _arguments_json(call.arguments),
                "Invalid ChatGPT plan tool arguments.",
            )
            used_ids.add(call.call_id)
            calls.append(ToolCall(name=call.name, args=call.arguments, id=call.call_id))
            if call.namespace:
                namespaces[call.call_id] = call.namespace

        metadata = {_TOOL_NAMESPACES: namespaces} if namespaces else {}
        message = AIMessage(content=response.text, tool_calls=calls, additional_kwargs=metadata)
        return ChatResult(generations=[ChatGeneration(message=message)])


def plan_model(*, orchestrator: bool = False) -> PlanChatModel:
    """Snapshot the active connection and model without contacting the account."""
    selection = require_plan_selection()
    return PlanChatModel(selection=selection.for_orchestrator() if orchestrator else selection)
