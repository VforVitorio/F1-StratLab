"""Verify the direct conditional specialists with a fake chat provider."""

from itertools import islice
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.strategy.inference import direct_conditional

_DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(autouse=True)
def forbid_external_chat(monkeypatch):
    import langchain.agents
    import langchain_openai

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected chat provider construction or ReAct graph")

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", forbidden)
    monkeypatch.setattr(langchain.agents, "create_agent", forbidden)
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)


@pytest.fixture(scope="module")
def replay_laps():
    race = _DATA / "raw/2025/Lusail"
    featured_file = _DATA / "processed/laps_featured_2025.parquet"
    if not all(
        path.exists()
        for path in (
            race / "laps.parquet",
            featured_file,
            _DATA / "models/pit_prediction/lgbm_undercut_v1.pkl",
        )
    ):
        pytest.skip("requires local Lusail replay data and N15/N16 weights")

    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    replay = RaceReplayEngine(race, driver_code="NOR", team="McLaren", interval_seconds=0)
    states = list(islice(replay.replay(), 18))
    featured = augment_featured_laps(pd.read_parquet(featured_file), 2025)
    return states, _scope_laps_to_gp(featured, states[-1])


def test_fast_runs_pit_tools_and_keeps_early_and_late_rails(replay_laps):
    states, laps = replay_laps
    pit = direct_conditional.run_pit({**states[11], "laps_to_cliff": 0.5}, laps, profile="fast")
    assert pit.action in {"PIT_NOW", "UNDERCUT"}
    assert pit.recommended_lap == states[11]["lap_number"]
    assert 0 < pit.stop_duration_p05 <= pit.stop_duration_p50 <= pit.stop_duration_p95
    assert pit.compound_recommendation != states[11]["driver"]["compound"]
    assert pit.undercut_target in {rival["driver"] for rival in states[11]["rivals"]}

    early = direct_conditional.run_pit({**states[1], "laps_to_cliff": 0.5}, laps, profile="fast")
    assert early.action == "STAY_OUT"
    assert early.recommended_lap is None

    state = states[11]
    late_state = {
        **state,
        "session_meta": {**state["session_meta"], "total_laps": state["lap_number"] + 3},
        "sc_currently_active": True,
        "vsc_active": True,
        "laps_to_cliff": 2.5,
    }
    late = direct_conditional.run_pit(late_state, laps, profile="fast")
    assert late.action == "STAY_OUT"
    assert late.sc_reactive is True


def _chunk(year=2025):
    from src.rag.retriever import RegulationChunk

    return RegulationChunk(
        text="A wet-tyre requirement applies only when the formation lap starts behind the SC.",
        article="Article 30.5",
        doc_type="sporting",
        year=year,
        score=0.82,
        section_title="Tyre specifications",
    )


def test_fast_rag_preserves_sources_and_rejects_other_seasons(monkeypatch):
    from src.agents import rag_agent

    questions = []

    def query(question, *, year):
        questions.append((question, year))
        return [_chunk(), _chunk(2024)]

    monkeypatch.setattr(rag_agent, "get_retriever", lambda: SimpleNamespace(query=query))
    sc = SimpleNamespace(sc_currently_active=True, sc_prob_3lap=0.0)
    race = SimpleNamespace(compound="MEDIUM")
    lap_state = {"session_meta": {"year": 2025}}
    assert direct_conditional.run_conditional(
        set(), lap_state, None, None, race, None, sc_prob_threshold=0.3, profile="fast"
    ) == (None, None, None)

    pit, answer, payload = direct_conditional.run_conditional(
        {"N30"}, lap_state, None, sc, race, None, sc_prob_threshold=0.3, profile="fast"
    )
    assert pit is None
    assert len(questions) == 1
    assert questions[0][1] == 2025
    assert "ordinary race" in questions[0][0]
    assert "only when the formation lap" in answer
    assert payload["question"] == questions[0][0]
    assert payload["articles"] == ["Article 30.5"]
    assert payload["chunks"] == [
        {
            "text": _chunk().text,
            "article": "Article 30.5",
            "doc_type": "sporting",
            "year": 2025,
            "score": 0.82,
            "section_title": "Tyre specifications",
        }
    ]
    assert direct_conditional.run_rag("What applies?", 2023, profile="fast") is None


def test_rag_degrades_only_for_a_locked_store(monkeypatch):
    from src.agents import rag_agent
    from src.rag.store_lock import QDRANT_LOCK_SIGNATURE

    def unavailable():
        raise RuntimeError(QDRANT_LOCK_SIGNATURE)

    monkeypatch.setattr(rag_agent, "get_retriever", unavailable)
    assert direct_conditional.run_rag("What applies?", 2025, profile="rich") is None

    def corrupt():
        raise RuntimeError("Collection is corrupt")

    monkeypatch.setattr(rag_agent, "get_retriever", corrupt)
    with pytest.raises(RuntimeError, match="Collection is corrupt"):
        direct_conditional.run_rag("What applies?", 2025, profile="fast")


def test_rich_prepares_clients_and_calls_once_per_specialist(replay_laps, monkeypatch):
    import langchain_openai
    from langchain_core.runnables import RunnableLambda

    from src.agents import rag_agent

    requests = []
    schemas = []

    class FakeChat:
        def __init__(self, **options):
            assert options["max_retries"] == 0

        def with_structured_output(self, schema, **options):
            schemas.append(schema.__name__)

            def explain(messages):
                requests.append(messages[-1].content)
                if "answer" in schema.model_fields:
                    return schema(answer="Article 30.5 only applies at a wet formation-lap start.")
                return schema(reasoning="Fake provider explanation.")

            return RunnableLambda(explain)

    def query(question, *, year):
        return [_chunk(year)]

    def no_prewarm_retrieval():
        pytest.fail("preparing clients must leave retrieval lazy")

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeChat)
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_LLM_MODEL_AGENTS", "direct-conditional-test")
    monkeypatch.setattr(rag_agent, "get_retriever", no_prewarm_retrieval)
    direct_conditional.prepare_clients()
    assert set(schemas) == {"_PitExplanation", "_RegulationAnswer", "RadioSynthesis"}
    assert requests == []
    monkeypatch.setattr(rag_agent, "get_retriever", lambda: SimpleNamespace(query=query))

    states, laps = replay_laps
    state = states[11]
    sc = SimpleNamespace(sc_currently_active=True, sc_prob_3lap=0.0, vsc_active=False)
    race = SimpleNamespace(compound=state["driver"]["compound"])
    tire = SimpleNamespace(laps_to_cliff_p50=0.5, laps_to_cliff_p10=0.25)
    fast_pit, _, _ = direct_conditional.run_conditional(
        {"N28"}, state, tire, sc, race, laps, sc_prob_threshold=0.3, profile="fast"
    )
    pit, answer, _ = direct_conditional.run_conditional(
        {"N28", "N30"}, state, tire, sc, race, laps, sc_prob_threshold=0.3, profile="rich"
    )
    assert pit.action == fast_pit.action
    assert pit.stop_duration_p50 == fast_pit.stop_duration_p50
    assert pit.reasoning == "Fake provider explanation."
    assert answer == "Article 30.5 only applies at a wet formation-lap start."
    assert "stop_duration_p50" in requests[0]
    assert _chunk().text in requests[1]

    radio_state = {
        "lap": 12,
        "rcm_events": [{"message": "SAFETY CAR DEPLOYED", "category": "SafetyCar"}],
    }
    fast = direct_conditional.run_radio(radio_state, laps, profile="fast")
    rich = direct_conditional.run_radio(radio_state, laps, profile="rich")
    assert fast.rcm_events == rich.rcm_events
    assert fast.alerts == rich.alerts
    assert any(alert["event_type"] == "SAFETY_CAR_DEPLOYED" for alert in fast.alerts)
    assert not fast.corrections
    assert rich.reasoning == "Fake provider explanation."
    assert len(requests) == 3
