"""Verify direct specialist routing and real output schemas with synthetic responses."""

import json
import socket
from types import SimpleNamespace

import pandas as pd
import pytest

from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope
from src.rag.retriever import RegulationChunk
from src.strategy.inference import direct_conditional, direct_models


@pytest.mark.parametrize("profile", ["rich", "fast"])
def test_direct_specialists_use_only_the_selected_plan(monkeypatch, profile, plan_agent_artifacts):
    import langchain_openai

    from src.agents.pit_strategy_agent import PitStrategyOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.tire_agent import TireOutput
    from src.f1_strat_manager.plan_transport import PlanResult

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected network or legacy provider access")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", forbidden)
    monkeypatch.setattr(direct_models, "_build_explainer", forbidden)
    monkeypatch.setattr(direct_conditional, "_build_client", forbidden)
    monkeypatch.setenv("F1_LLM_PROVIDER", "chatgpt")

    selection = PlanSelection(
        "a" * 64, "fixture-specialist", effort="low", orchestrator_model="fixture-n31"
    )
    correction = {
        "driver": "NOR",
        "original_intent": "INFORMATION",
        "suggested_intent": "WARNING",
        "span": "Tyres are cold",
        "reason": "Cold tyres can affect grip.",
    }
    responses = {
        "_Explanation": {"reasoning": "Synthetic explanation."},
        "_PitExplanation": {"reasoning": "Synthetic pit explanation."},
        "_RegulationAnswer": {"answer": "Article 48.3 applies in the stated situation."},
        "RadioSynthesis": {
            "reasoning": "Synthetic radio explanation.",
            "corrections": [correction],
        },
    }
    schemas = []

    def respond(active_selection, *, text_format, input_items, **kwargs):
        assert active_selection == selection
        assert input_items[0]["role"] == "user"
        name = text_format["name"]
        response = responses[name]
        assert text_format["type"] == "json_schema"
        assert text_format["strict"] is True
        assert set(text_format["schema"]["required"]) == set(response)
        schemas.append(name)
        return PlanResult(json.dumps(response), (), [])

    monkeypatch.setattr("src.f1_strat_manager.plan_model.run_plan_response", respond)

    tire = TireOutput("MEDIUM", 10, 0.1, 15.0, 17.0, 20.0, "Lusail")
    situation = RaceSituationOutput(None, 0.01, 5.0, 0.1)
    pit = PitStrategyOutput("STAY_OUT", None, "MEDIUM", 0.0, 0.0, 0.0, None, None, False, "")
    for module, name, output in (
        (direct_models, "_tire_agent", tire),
        (direct_models, "_situation_agent", situation),
        (direct_conditional, "_pit_agent", pit),
    ):
        agent = SimpleNamespace(run_direct_from_state=lambda *args, output=output: output)
        monkeypatch.setattr(module, name, lambda agent=agent: agent)
    chunk = RegulationChunk("Synthetic FIA passage.", "Article 48.3", "sporting", 2025, 1.0)
    monkeypatch.setattr(direct_conditional, "_retrieve_regulations", lambda *args: [chunk])

    laps = pd.DataFrame()
    lap = {"lap_number": 20, "year": 2025, "driver": {"compound": "MEDIUM"}}
    with plan_scope(selection):
        tire_output = direct_models.run_tire(lap, laps, profile=profile)
        situation_output = direct_models.run_situation(lap, laps, profile=profile)
        radio = direct_conditional.run_radio({"lap": 20}, laps, profile=profile)
        pit_output, answer, regulation = direct_conditional.run_conditional(
            {"N28", "N30"},
            lap,
            tire_output,
            situation_output,
            SimpleNamespace(compound="MEDIUM"),
            laps,
            sc_prob_threshold=0.1,
            profile=profile,
        )

    assert tire_output.laps_to_cliff_p50 == 17.0
    assert situation_output.sc_prob_3lap == 0.01
    assert pit_output.action == "STAY_OUT"
    assert regulation["articles"] == ["Article 48.3"]
    if profile == "rich":
        assert schemas == [
            "_Explanation",
            "_Explanation",
            "RadioSynthesis",
            "_PitExplanation",
            "_RegulationAnswer",
        ]
        assert tire_output.reasoning == "Synthetic explanation."
        assert situation_output.reasoning.endswith("Synthetic explanation.")
        assert pit_output.reasoning == "Synthetic pit explanation."
        assert radio.reasoning == "Synthetic radio explanation."
        assert radio.corrections == [correction]
        assert answer == responses["_RegulationAnswer"]["answer"]
    else:
        assert schemas == []
        assert radio.reasoning == ""
        assert answer == "Article 48.3\nSynthetic FIA passage."
