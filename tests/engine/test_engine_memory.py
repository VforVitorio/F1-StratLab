"""Verify replay memory forwarding, ownership and recommendation assembly."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS
from tests.engine.ast_helpers import kwargs_passed_by

ROOT = Path(__file__).parent.parent.parent
pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)

FIXTURE = ROOT / "tests" / "fixtures" / "mini_race.parquet"
TRIGGER = "SC deployed within 3 laps"


def _memory_with_one_lap(lap: int = 5):
    from src.strategy.inference.decision_memory import DecisionMemory

    memory = DecisionMemory()
    memory.record(
        lap,
        SimpleNamespace(
            action="STAY_OUT",
            pit_lap_target=22,
            contingencies=[SimpleNamespace(trigger=TRIGGER, switch_to="PIT_NOW", priority="HIGH")],
        ),
    )
    return memory


def _race_state(lap: int = 6):
    from src.agents.strategy_orchestrator import RaceState

    return RaceState(
        driver="NOR",
        lap=lap,
        total_laps=57,
        position=5,
        compound="MEDIUM",
        tyre_life=10,
        gap_ahead_s=2.0,
        pace_delta_s=0.0,
        risk_tolerance=0.5,
        air_temp=25.0,
        track_temp=35.0,
    )


@pytest.fixture
def rich_call(monkeypatch):
    """Capture the arguments `run_lap` hands to `_run_rich`, without running it."""
    from src.strategy.inference import engine

    seen: dict = {}

    def _capture(*args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return ("rec", None, {})

    monkeypatch.setattr(engine, "_run_rich", _capture)
    return seen


@pytest.mark.unit
def test_run_lap_renders_the_memory_into_a_block_for_the_rich_path(rich_call):
    from src.strategy.inference.engine import run_lap

    run_lap(_race_state(), pd.read_parquet(FIXTURE), None, memory=_memory_with_one_lap())

    block = rich_call["args"][-1]
    assert "DECISION MEMORY" in block
    assert TRIGGER in block


@pytest.mark.unit
def test_run_lap_without_memory_sends_an_empty_block(rich_call):
    from src.strategy.inference.engine import run_lap

    run_lap(_race_state(), pd.read_parquet(FIXTURE), None)

    assert rich_call["args"][-1] == ""


@pytest.mark.unit
def test_the_rich_path_passes_the_block_to_the_prompt_builder():
    from src.strategy.inference import engine

    passed = kwargs_passed_by(engine._run_rich, "_build_orchestrator_prompt")

    assert "memory_block" in passed, (
        "the rich path builds the prompt without the memory block, so every surface "
        "that wires an accumulator is accumulating into nothing"
    )


@pytest.mark.unit
def test_run_lap_does_not_record_into_the_memory_it_is_given(rich_call):
    from src.strategy.inference.engine import run_lap

    memory = _memory_with_one_lap()
    before = memory.block()

    run_lap(_race_state(), pd.read_parquet(FIXTURE), None, memory=memory)

    assert memory.block() == before, (
        "run_lap mutated the caller's DecisionMemory; the accumulator is caller-owned "
        "and the engine must only read it"
    )


def test_the_no_llm_profile_accepts_a_memory_and_ignores_it():
    from src.strategy.inference.engine import run_lap

    laps_df = pd.read_parquet(FIXTURE)
    memory = _memory_with_one_lap()

    with_memory = run_lap(_race_state(), laps_df, None, profile="no-llm", memory=memory)[0]
    without = run_lap(_race_state(), laps_df, None, profile="no-llm")[0]

    assert with_memory.action == without.action
    assert memory.block() is not None


@pytest.mark.parametrize(
    ("action", "proposed", "planned", "target"),
    [
        ("STAY_OUT", None, None, None),
        ("STAY_OUT", 34, 34, None),
        ("PIT_NOW", None, 32, None),
        ("UNDERCUT", None, 32, "PIA"),
        ("OVERCUT", None, 33, "PIA"),
        ("ALERT", None, None, None),
    ],
)
def test_replay_plan_follows_final_action(action, proposed, planned, target):
    from src.agents.strategy_orchestrator import _assemble_recommendation
    from src.strategy.inference.no_llm import _deterministic_synthesis

    synth = _deterministic_synthesis(action, None, profile="fast")
    synth.pit_lap_target = proposed
    pit = SimpleNamespace(
        recommended_lap=None if action == "PIT_NOW" else 32,
        compound_recommendation="HARD",
        undercut_target="PIA",
    )
    rec = _assemble_recommendation(synth, pit, {}, "", current_lap=32, total_laps=57)
    assert rec.pit_lap_target == planned
    assert rec.compound_next == ("HARD" if planned else None)
    assert rec.undercut_target == target


def test_local_provider_is_exclusive_through_final_synthesis(monkeypatch):
    from src.strategy.inference import engine

    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_STRAT_PARALLEL_AGENTS", "1")

    def assert_exclusive(*args, **kwargs):
        lock = engine.provider_session()
        assert not lock.acquire(blocking=False)
        return "exclusive"

    monkeypatch.setattr(engine, "_run_rich", assert_exclusive)
    for profile in ("rich", "fast"):
        assert (
            engine.run_lap(_race_state(), pd.read_parquet(FIXTURE), profile=profile) == "exclusive"
        )
