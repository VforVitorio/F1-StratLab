"""Exercise the specialist graphs with synthetic responses and no network."""

import json
import socket
from types import SimpleNamespace

import pandas as pd
import pytest
from langchain_core.messages import ToolMessage

from src.agents import radio_agent, rag_agent
from src.f1_strat_manager.chatgpt_responses import ChatGPTResponsesError
from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope
from src.f1_strat_manager.plan_transport import PlanCall, PlanResult
from src.rag import retriever

_FIRST = PlanSelection("a" * 64, "fixture-first", "low", orchestrator_model="fixture-n31")
_SECOND = PlanSelection("b" * 64, "fixture-second")
_CALL_ID = "fixture_call_1"


def _unexpected(*args, **kwargs):
    pytest.fail("Unexpected network, credential store, or legacy client access")


@pytest.fixture(autouse=True)
def offline_plan(monkeypatch):
    monkeypatch.setenv("F1_LLM_PROVIDER", "chatgpt")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setattr(socket.socket, "connect", _unexpected)
    monkeypatch.setattr(socket.socket, "connect_ex", _unexpected)
    monkeypatch.setattr(socket, "getaddrinfo", _unexpected)
    monkeypatch.setattr("langchain_openai.ChatOpenAI", _unexpected)
    monkeypatch.setattr("src.f1_strat_manager.chatgpt_credentials.CredentialStore", _unexpected)
    monkeypatch.setattr("src.f1_strat_manager.plan_transport.auth_for", _unexpected)


@pytest.fixture
def tool_loop(monkeypatch):
    requests = []

    def script(name, arguments, expected_output, answer):
        def respond(selection, *, instructions, input_items, tools, text_format):
            requests.append(selection)
            assert instructions
            assert text_format is None
            schema = next(tool["parameters"] for tool in tools if tool["name"] == name)
            assert schema["additionalProperties"] is False
            assert set(arguments) <= schema["properties"].keys()
            assert "config" not in schema["properties"]
            assert input_items[0]["role"] == "user"
            if len(input_items) == 1:
                return PlanResult("", (PlanCall(name, arguments, _CALL_ID, "f1_stratlab"),), [])

            _, call, output = input_items
            assert call == {
                "type": "function_call",
                "name": name,
                "call_id": _CALL_ID,
                "namespace": "f1_stratlab",
                "arguments": json.dumps(arguments),
            }
            assert output["type"] == "function_call_output"
            assert output["call_id"] == _CALL_ID
            assert expected_output in output["output"]
            return PlanResult(answer, (), [])

        monkeypatch.setattr("src.f1_strat_manager.plan_model.run_plan_response", respond)

    return script, requests


@pytest.mark.parametrize(
    "specialist,tool_name,arguments,output",
    [
        (
            "tire",
            "predict_tire_deg_tool",
            {"driver": "NOR", "compound_id": "C2", "tyre_life": 12},
            "No laps found for driver NOR",
        ),
        (
            "situation",
            "predict_sc_tool",
            {"lap_number": 12},
            "Insufficient lap data at lap 12",
        ),
        (
            "pit",
            "recommend_compound_tool",
            {"driver": "NOR", "lap_number": 12, "current_compound": "MEDIUM"},
            "Recommended: HARD",
        ),
    ],
)
def test_specialist_tool_loop_uses_current_selection(
    specialist, tool_name, arguments, output, tool_loop, plan_agent_artifacts
):
    from src.agents.pit_strategy_agent import PitStrategyAgent
    from src.agents.race_situation_agent import RaceSituationAgent
    from src.agents.tire_agent import TireAgent

    agent_type = {"tire": TireAgent, "situation": RaceSituationAgent, "pit": PitStrategyAgent}[
        specialist
    ]
    script, requests = tool_loop
    script(tool_name, arguments, output, "Local evidence received.")

    agent = object.__new__(agent_type)
    agent.laps_df = pd.DataFrame(columns=["Driver", "LapNumber", "Compound", "TyreLife"])
    agent.session_meta = {"current_lap": 12, "total_laps": 50}
    agent._live_drivers = {"NOR"}
    agent.cfg = SimpleNamespace(dry_compounds=("SOFT", "MEDIUM", "HARD"))
    agent._tools = agent._build_tools()
    legacy_graph = object()
    agent._react_agent = legacy_graph
    agent._react_provider = "lmstudio"

    for selection in (_FIRST, _SECOND):
        with plan_scope(selection):
            graph = agent.get_react_agent()
            messages = graph.invoke({"messages": [("user", "Check lap 12.")]})["messages"]
        assert isinstance(messages[-2], ToolMessage)
        assert messages[-2].tool_call_id == _CALL_ID
        assert output in messages[-2].content
        assert messages[-1].content == "Local evidence received."

    assert requests == [_FIRST, _FIRST, _SECOND, _SECOND]
    assert agent.get_react_agent(provider="lmstudio") is legacy_graph


@pytest.mark.parametrize(
    "answer,violations",
    [("See Article 55.8.", []), ("See Articles 55.8 and 99.1.", ["article 99.1"])],
)
def test_rag_citations_come_from_the_season_scoped_tool(monkeypatch, tool_loop, answer, violations):
    script, requests = tool_loop
    question = "What applies under the safety car?"
    chunk = retriever.RegulationChunk(
        "Synthetic safety car passage.", "Article 55.8", "Sporting", 2025, 0.9
    )
    queries = []

    def query(text, *, year):
        queries.append((text, year))
        return [chunk]

    monkeypatch.setattr(retriever, "get_retriever", lambda: SimpleNamespace(query=query))
    legacy_graph = object()
    monkeypatch.setattr(rag_agent, "_rag_agent", legacy_graph)
    monkeypatch.setattr(rag_agent, "_rag_agent_provider", "openai")
    script("query_rag_tool", {"question": question}, chunk.text, answer)

    with plan_scope(_FIRST):
        context = rag_agent.run_rag_agent(question, year=2025)

    assert queries == [(question, 2025)]
    assert requests == [_FIRST, _FIRST]
    assert context.answer == answer
    assert context.chunks == [chunk]
    assert context.articles == ["Article 55.8"]
    assert context.citation_violations == violations
    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    assert rag_agent.get_rag_react_agent() is legacy_graph


def test_radio_synthesis_uses_current_selection(monkeypatch):
    legacy_client = object()
    monkeypatch.setattr(radio_agent, "_structured_llm", legacy_client)
    monkeypatch.setattr(radio_agent, "_structured_llm_provider", "openai")
    requests = []

    def respond(selection, *, instructions, input_items, tools, text_format):
        requests.append(selection)
        assert instructions == radio_agent._RADIO_SYSTEM_PROMPT
        assert input_items[0]["role"] == "user"
        assert tools is None
        assert text_format["name"] == "RadioSynthesis"
        return PlanResult(json.dumps({"reasoning": selection.model, "corrections": []}), (), [])

    monkeypatch.setattr("src.f1_strat_manager.plan_model.run_plan_response", respond)
    for selection in (_FIRST, _SECOND):
        with plan_scope(selection):
            result = radio_agent._synthesize_radio(12, [], [], radio_agent._get_radio_llm)
        assert result == (selection.model, [])

    assert requests == [_FIRST, _SECOND]
    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    assert radio_agent._get_radio_llm() is legacy_client


def test_plan_quota_error_does_not_fall_back(monkeypatch):
    def deny(*args, **kwargs):
        raise ChatGPTResponsesError("Synthetic quota failure", status_code=429)

    monkeypatch.setattr("src.f1_strat_manager.plan_model.run_plan_response", deny)
    with plan_scope(_FIRST), pytest.raises(ChatGPTResponsesError, match="Synthetic quota failure"):
        rag_agent.run_rag_agent("What applies under the safety car?", year=2025)
