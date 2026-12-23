"""Exercise the direct specialists with replay data and a fake provider."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from itertools import islice
from pathlib import Path
from threading import Barrier

import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS

_DATA = Path(__file__).resolve().parents[2] / "data"
_RACE = _DATA / "raw" / "2025" / "Lusail"
_FEATURED = _DATA / "processed" / "laps_featured_2025.parquet"
pytestmark = pytest.mark.skipif(
    not (HAS_TIRE_MODELS and (_RACE / "laps.parquet").exists() and _FEATURED.exists()),
    reason="requires local Lusail replay data and specialist model weights",
)


@pytest.fixture(scope="module")
def replay_laps():
    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    replay = RaceReplayEngine(_RACE, driver_code="NOR", team="McLaren", interval_seconds=0.0)
    states = list(islice(replay.replay(), 18))
    featured = augment_featured_laps(pd.read_parquet(_FEATURED), 2025)
    return states, _scope_laps_to_gp(featured, states[11])


@pytest.fixture(autouse=True)
def direct(monkeypatch):
    import langchain.agents
    import langchain_openai

    from src.strategy.inference import direct_models

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected provider construction or ReAct graph")

    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", forbidden)
    monkeypatch.setattr(langchain.agents, "create_agent", forbidden)
    return direct_models


def test_fast_scores_a_worn_tyre_and_only_in_domain_overtakes(direct, replay_laps):
    states, laps = replay_laps
    state = states[11]
    tire = direct.run_tire(state, laps, profile="fast")
    situation = direct.run_situation(state, laps, profile="fast")
    out_of_range = direct.run_situation(states[17], laps, profile="fast")

    assert tire.cumulative_deg_s is not None
    assert tire.laps_to_cliff_p10 < tire.laps_to_cliff_p90
    assert tire.reasoning == ""
    assert situation.overtake_prob is not None
    assert 0.0 < situation.gap_ahead_s <= 2.5
    assert 0.0 < situation.sc_prob_3lap < 1.0
    assert situation.reasoning == ""
    assert out_of_range.gap_ahead_s > 2.5
    assert out_of_range.overtake_prob is None


def test_wet_tyre_retains_its_conservative_fallback(direct, replay_laps):
    states, laps = replay_laps
    state = deepcopy(states[11])
    state["driver"]["compound"] = "INTERMEDIATE"

    tire = direct.run_tire(state, laps, profile="rich")

    assert tire.cumulative_deg_s is None
    assert tire.laps_to_cliff_p50 == 30.0
    assert "conservative defaults" in tire.reasoning


def test_fast_replay_refreshes_scores_between_syntheses(replay_laps, monkeypatch):
    from src.agents.race_state_builder import build_race_state
    from src.agents.strategy_orchestrator import _LLMSynthesis
    from src.strategy.inference import direct_conditional, engine
    from src.strategy.inference.decision_memory import DecisionMemory

    states, laps = replay_laps
    memory = DecisionMemory()
    calls = []

    class Synthesis:
        def invoke(self, prompt):
            calls.append(state.lap)
            return _LLMSynthesis(
                action="STAY_OUT",
                reasoning="Test explanation",
                confidence=0.7,
                pace_mode="NEUTRAL",
                risk_posture="BALANCED",
            )

    monkeypatch.setattr(engine, "_get_orchestrator_llm", Synthesis)
    monkeypatch.setattr(direct_conditional, "run_rag", lambda *_args, **_kwargs: None)
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "4")
    scores = []
    for lap in states[9:18]:
        state = build_race_state(lap, driver="NOR", rcm_events=[])
        recommendation, _, _ = engine.run_lap(state, laps, lap, profile="fast", memory=memory)
        memory.record(state.lap, recommendation)
        if state.lap not in calls:
            assert recommendation.reasoning.startswith("[fast mode")
            assert recommendation.confidence == 0
        scores.append(recommendation.scenario_scores)
    assert calls == [10, 14, 18]
    assert scores[0] != scores[1]


def test_rich_uses_the_prepared_client_once_per_specialist(direct, replay_laps, monkeypatch):
    import langchain_openai
    from langchain_core.runnables import RunnableLambda

    constructions = []
    prompts = []

    class FakeChat:
        def __init__(self, **options):
            constructions.append(options)

        def with_structured_output(self, schema, **options):
            def explain(messages):
                prompts.append(messages[-1].content)
                return schema(reasoning="Fake provider explanation.")

            return RunnableLambda(explain)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeChat)
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_LLM_MODEL_AGENTS", "direct-models-test")

    direct.prepare_clients()
    assert len(constructions) == 1
    assert prompts == []

    states, laps = replay_laps
    state = deepcopy(states[11])
    state["rcm_events"] = [{"message": "SAFETY CAR DEPLOYED", "category": "SafetyCar"}]
    tire_fast = direct.run_tire(state, laps, profile="fast")
    situation_fast = direct.run_situation(state, laps, profile="fast")
    assert prompts == []

    tire = direct.run_tire(state, laps, profile="rich")
    situation = direct.run_situation(state, laps, profile="rich")

    assert len(constructions) == 1
    assert len(prompts) == 2
    assert '"laps_to_cliff_p50"' in prompts[0]
    assert '"sc_prob_3lap": 1.0' in prompts[1]
    assert tire == replace(tire_fast, reasoning="Fake provider explanation.")
    assert situation.reasoning.startswith(situation_fast.reasoning.strip())
    assert situation.reasoning.endswith("Fake provider explanation.")
    assert replace(situation, reasoning=situation_fast.reasoning) == situation_fast


@pytest.mark.parametrize(
    ("message", "is_neutralized", "is_vsc"),
    [
        ("SAFETY CAR IN THIS LAP", True, False),
        ("VIRTUAL SAFETY CAR DEPLOYED", True, True),
        ("VIRTUAL SAFETY CAR ENDING", False, False),
    ],
)
def test_fast_keeps_rcm_and_unknown_overtake_semantics(
    direct, replay_laps, message, is_neutralized, is_vsc
):
    states, laps = replay_laps
    state = deepcopy(states[11])
    state["driver"]["position"] = None
    state["rcm_events"] = [{"message": message, "category": "SafetyCar"}]

    result = direct.run_situation(state, laps, profile="fast")

    assert result.sc_currently_active is is_neutralized
    assert result.vsc_active is is_vsc
    assert result.gap_ahead_s is None
    if is_neutralized:
        assert result.overtake_prob == 0.0
        assert result.sc_prob_3lap == 1.0
    else:
        assert result.overtake_prob is None
        assert 0.0 < result.sc_prob_3lap < 1.0


def test_parallel_requests_keep_lap_state_and_torch_rng(direct, replay_laps):
    import torch

    states, laps = replay_laps
    first, second = states[11], states[17]
    rng_before = torch.random.get_rng_state()

    def predict(state):
        return (
            direct.run_tire(state, laps, profile="fast"),
            direct.run_situation(state, laps, profile="fast"),
        )

    start = Barrier(2, timeout=10)

    def concurrent_prediction(state):
        start.wait()
        return predict(state)

    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent = list(pool.map(concurrent_prediction, [first, second]))

    expected = [predict(first), predict(second)]
    assert expected[0][0] != expected[1][0]
    assert expected[0][1] != expected[1][1]
    assert concurrent == expected
    assert torch.equal(torch.random.get_rng_state(), rng_before)
