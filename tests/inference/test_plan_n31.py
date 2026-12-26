"""Exercise fast N31 through the guarded Responses transport with synthetic laps."""

import json
import socket
from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pandas as pd
import pytest
from langchain_core.caches import InMemoryCache
from langchain_core.language_models import chat_models

from src.f1_strat_manager import plan_transport
from src.f1_strat_manager.chatgpt_auth import PlanAuth
from src.f1_strat_manager.chatgpt_responses import ChatGPTResponsesError
from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope
from src.strategy import startup
from src.strategy.inference import warmup
from src.strategy.inference.decision_memory import DecisionMemory

_FIRST = PlanSelection("a" * 64, "fixture-model")
_SECOND = PlanSelection("b" * 64, "fixture-model")


def _unexpected(*args, **kwargs):
    pytest.fail("Unexpected network, provider, or global generation cache access")


@pytest.fixture(scope="module")
def n31(plan_agent_artifacts):
    from src.agents import strategy_orchestrator

    return strategy_orchestrator


@pytest.fixture(autouse=True)
def offline_plan(monkeypatch, n31):
    import langchain_openai

    monkeypatch.setenv("F1_LLM_PROVIDER", "chatgpt")
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "4")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.delenv("F1_CHATGPT_CONNECTION_ID", raising=False)
    monkeypatch.delenv("F1_CHATGPT_MODEL", raising=False)
    monkeypatch.setattr(socket.socket, "connect", _unexpected)
    monkeypatch.setattr(socket.socket, "connect_ex", _unexpected)
    monkeypatch.setattr(socket, "getaddrinfo", _unexpected)
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", _unexpected)
    monkeypatch.setattr(plan_transport, "auth_for", _unexpected)

    cache = InMemoryCache()
    monkeypatch.setattr(cache, "lookup", _unexpected)
    monkeypatch.setattr(cache, "update", _unexpected)
    monkeypatch.setattr(chat_models, "get_llm_cache", lambda: cache)

    # A legacy singleton must survive both plan construction and invocation.
    singleton = object()
    monkeypatch.setattr(n31, "_orchestrator_llm", singleton)
    monkeypatch.setattr(n31, "_orchestrator_llm_provider", "openai")
    yield
    assert n31._orchestrator_llm is singleton
    assert n31._orchestrator_llm_provider == "openai"


@pytest.fixture
def run_fast_lap(monkeypatch, n31):
    from src.agents.pace_agent import PaceOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.tire_agent import TireOutput
    from src.strategy.inference import engine

    state = n31.RaceState(
        driver="NOR",
        lap=20,
        total_laps=57,
        position=3,
        compound="MEDIUM",
        tyre_life=10,
        gap_ahead_s=5.0,
        pace_delta_s=0.1,
        air_temp=25.0,
        track_temp=30.0,
    )
    outputs = (
        PaceOutput(95.0, 0.1, 0.2, 94.0, 96.0, "Synthetic pace"),
        TireOutput("MEDIUM", 10, 0.1, 15.0, 17.0, 20.0, "Lusail"),
        RaceSituationOutput(None, 0.01, 5.0, 0.1),
        RadioOutput(),
    )
    monkeypatch.setattr(engine, "run_always_on", lambda *args, **kwargs: outputs)
    laps = pd.DataFrame({"GP_Name": ["Lusail", "Lusail"], "LapNumber": [20, 21]})

    def run(memory, lap=20):
        return engine.run_lap(
            state.model_copy(update={"lap": lap}),
            laps,
            {"year": 2025, "session_meta": {"gp_name": "Lusail"}},
            profile="fast",
            memory=memory,
        )[0]

    return run


@pytest.fixture
def plan_http(monkeypatch, n31):
    requests = []

    def use_response(outcome="completed"):
        def auth_for(connection_id):
            def dispatch(request):
                path = (request.method, request.url.path)
                requests.append((connection_id, *path))
                assert request.url.host == "api.openai.com"
                if path == ("GET", "/v1/models"):
                    model = {
                        "slug": "fixture-model",
                        "display_name": "Fixture",
                        "visibility": "list",
                    }
                    return httpx.Response(200, json={"models": [model]})

                assert path == ("POST", "/v1/responses")
                body = json.loads(request.content)
                assert body["model"] == "fixture-model"
                assert body["instructions"] == n31._ORCHESTRATOR_SYSTEM_PROMPT
                assert body["input"][0]["role"] == "user"
                assert "Synthetic pace" in body["input"][0]["content"]
                assert body["stream"] is True and body["store"] is False
                assert (
                    not {"temperature", "max_output_tokens", "previous_response_id"} & body.keys()
                )
                schema = body["text"]["format"]
                assert schema["name"] == "_LLMSynthesis" and schema["strict"] is True
                assert set(schema["schema"]["required"]) == set(n31._LLMSynthesis.model_fields)

                synthesis = n31._LLMSynthesis(
                    action="STAY_OUT",
                    reasoning=f"Hold position for {connection_id[0]}.",
                    confidence=0.82,
                    pace_mode="MANAGE",
                    risk_posture="BALANCED",
                    contingencies=[
                        n31.Contingency(
                            trigger="Safety Car deployed",
                            switch_to="PIT_NOW",
                            priority="HIGH",
                            rationale="Lower pit loss under neutralisation.",
                        )
                    ],
                ).model_dump()
                if outcome == "invalid_schema":
                    synthesis["confidence"] = "invalid"
                message = {
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": json.dumps(synthesis)}],
                }
                event = {
                    "type": "response.completed",
                    "response": {"status": "completed", "output": [message]},
                }
                if outcome == "interrupted":
                    event = {"type": "response.output_text.delta", "delta": json.dumps(synthesis)}
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    content=f"data: {json.dumps(event)}\n\n",
                )

            @contextmanager
            def client():
                auth = PlanAuth(lambda: "synthetic-placeholder")
                with auth.client(transport=httpx.MockTransport(dispatch)) as http_client:
                    yield http_client

            return SimpleNamespace(client=client)

        monkeypatch.setattr(plan_transport, "auth_for", auth_for)

    return use_response, requests


def test_fast_n31_synthesizes_once_per_eligible_lap_and_uses_current_selection(
    run_fast_lap, plan_http, n31
):
    use_response, requests = plan_http
    use_response()
    memory = DecisionMemory()
    with plan_scope(_FIRST):
        recommendation = run_fast_lap(memory)
        assert isinstance(recommendation, n31.StrategyRecommendation)
        assert recommendation.action == "STAY_OUT"
        assert recommendation.reasoning == "Hold position for a."
        assert recommendation.confidence == 0.82
        assert recommendation.pace_mode == "MANAGE"
        assert recommendation.contingencies[0].switch_to == "PIT_NOW"
        quiet = run_fast_lap(memory, lap=21)
        assert quiet.reasoning.startswith("[fast mode")
        assert quiet.confidence == 0

    with plan_scope(_SECOND):
        recommendation = run_fast_lap(DecisionMemory())
        assert recommendation.reasoning == "Hold position for b."

    assert requests == [
        (selection.connection_id, method, path)
        for selection in (_FIRST, _SECOND)
        for method, path in [("GET", "/v1/models"), ("POST", "/v1/responses")]
    ]


@pytest.mark.parametrize(
    "outcome,error",
    [("interrupted", "stream ended before"), ("invalid_schema", "did not match its schema")],
)
def test_fast_n31_failure_does_not_commit_a_lap(run_fast_lap, plan_http, outcome, error):
    use_response, requests = plan_http
    use_response(outcome)
    memory = DecisionMemory()
    with plan_scope(_FIRST), pytest.raises(ChatGPTResponsesError, match=error):
        run_fast_lap(memory)
    assert memory.fast_cadence is None
    assert requests == [
        (_FIRST.connection_id, "GET", "/v1/models"),
        (_FIRST.connection_id, "POST", "/v1/responses"),
    ]


def test_plan_warmup_prepares_local_specialists_without_provider_queries(monkeypatch):
    from src.agents import pace_agent
    from src.f1_strat_manager import chatgpt_credentials
    from src.rag import retriever

    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.setattr(
        chatgpt_credentials, "CredentialStore", lambda: SimpleNamespace(selection=lambda: None)
    )
    monkeypatch.setattr(pace_agent, "_get_default_pace_agent", lambda: None)
    monkeypatch.setattr(retriever, "get_retriever", _unexpected)
    monkeypatch.setattr(warmup, "_ping_provider", _unexpected)
    prepared = []
    monkeypatch.setattr(warmup, "prepare_local_specialists", lambda: prepared.append("local"))

    with pytest.raises(warmup.ComputeWarmupError, match="Select a ChatGPT connection and model"):
        startup.prewarm_models("fast", warm_nlp=False, compute=True)
    assert prepared == []

    with plan_scope(_FIRST):
        startup.prewarm_models("fast", warm_nlp=False, compute=True)
        startup.prewarm_models("rich", warm_nlp=False, compute=True)
    assert prepared == ["local", "local"]
