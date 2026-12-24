"""Exercise the LangChain adapter with synthetic Responses results only."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel

from src.f1_strat_manager.plan_model import PlanChatModel, PlanModelError
from src.f1_strat_manager.plan_selection import PlanSelection
from src.f1_strat_manager.plan_transport import PlanCall, PlanResult


class Decision(BaseModel, extra="forbid"):
    pit: bool
    reason: str


class LookupInput(BaseModel, extra="forbid"):
    query: str


def _model(monkeypatch, results):
    requests = []

    def run(selection, **kwargs):
        requests.append((selection, kwargs))
        return next(results)

    monkeypatch.setattr("src.f1_strat_manager.plan_model.run_plan_response", run)
    return PlanChatModel(selection=PlanSelection("a" * 64, "fixture-model")), requests


def test_structured_output_uses_strict_schema_and_returns_validated_model(monkeypatch):
    model, requests = _model(
        monkeypatch, iter([PlanResult('{"pit":true,"reason":"traffic"}', (), [])])
    )

    result = model.with_structured_output(Decision).invoke(
        [SystemMessage(content="Choose."), HumanMessage(content="Lap 4")]
    )

    assert result == Decision(pit=True, reason="traffic")
    selection, request = requests[0]
    assert selection.model == "fixture-model"
    assert request["instructions"] == "Choose."
    assert request["input_items"] == [{"role": "user", "content": "Lap 4"}]
    assert request["text_format"] == {
        "type": "json_schema",
        "name": "Decision",
        "schema": {
            "additionalProperties": False,
            "properties": {
                "pit": {"title": "Pit", "type": "boolean"},
                "reason": {"title": "Reason", "type": "string"},
            },
            "required": ["pit", "reason"],
            "title": "Decision",
            "type": "object",
        },
        "strict": True,
    }


@pytest.mark.parametrize(
    "text", ['{"pit":true}', '{"pit":true,"reason":"x","extra":1}', "not json"]
)
def test_structured_output_rejects_invalid_or_incomplete_json(monkeypatch, text):
    model, _ = _model(monkeypatch, iter([PlanResult(text, (), [])]))

    with pytest.raises(PlanModelError, match="structured output"):
        model.with_structured_output(Decision).invoke([HumanMessage(content="Choose")])


def test_tool_calls_roundtrip_through_langchain_history(monkeypatch):
    call = PlanCall("LookupInput", {"query": "weather"}, "call-1", "f1_stratlab")
    model, requests = _model(
        monkeypatch,
        iter(
            [
                PlanResult("", (call,), [{"type": "function_call", "call_id": "call-1"}]),
                PlanResult("Use the dry setup.", (), []),
            ]
        ),
    )
    bound = model.bind_tools([LookupInput])

    assistant = bound.invoke([HumanMessage(content="Check weather")])
    assert isinstance(assistant, AIMessage)
    assert assistant.tool_calls == [
        {"name": "LookupInput", "args": {"query": "weather"}, "id": "call-1", "type": "tool_call"}
    ]
    reply = bound.invoke(
        [
            HumanMessage(content="Check weather"),
            assistant,
            ToolMessage(content="Dry", tool_call_id="call-1", name="LookupInput"),
        ]
    )

    assert reply.content == "Use the dry setup."
    assert requests[1][1]["input_items"] == [
        {"role": "user", "content": "Check weather"},
        {
            "type": "function_call",
            "name": "LookupInput",
            "call_id": "call-1",
            "arguments": '{"query": "weather"}',
            "namespace": "f1_stratlab",
        },
        {"type": "function_call_output", "call_id": "call-1", "output": "Dry"},
    ]


@pytest.mark.parametrize(
    "history",
    [
        [
            AIMessage(
                content="",
                tool_calls=[{"name": "lookup", "args": {"query": "weather"}, "id": "call-1"}],
            )
        ],
        [ToolMessage(content="orphan", tool_call_id="call-1")],
    ],
    ids=["missing-tool-output", "orphan-tool-output"],
)
def test_interrupted_or_unmatched_tool_history_fails_before_dispatch(monkeypatch, history):
    model, requests = _model(monkeypatch, iter(()))

    with pytest.raises(PlanModelError):
        model.invoke(history)

    assert requests == []


def test_response_tool_call_without_binding_is_rejected(monkeypatch):
    unexpected = PlanCall("execute", {"command": "unsafe"}, "call-1", "f1_stratlab")
    model, requests = _model(monkeypatch, iter([PlanResult("", (unexpected,), [])]))

    with pytest.raises(PlanModelError, match="Unbound"):
        model.invoke([HumanMessage(content="Proceed")])

    assert len(requests) == 1
