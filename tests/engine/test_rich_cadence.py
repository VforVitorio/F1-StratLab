"""Exercise rich cadence policy and its Arcade replay path offline."""

from dataclasses import replace
from itertools import islice
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.strategy.inference import rich_cadence
from src.strategy.inference.decision_memory import DecisionMemory
from tests.conftest import HAS_TIRE_MODELS

_DATA = Path(__file__).resolve().parents[2] / "data"
_RACE = _DATA / "raw" / "2025" / "Lusail"
_FEATURED = _DATA / "processed" / "laps_featured_2025.parquet"


def _hold(**changes):
    fields = {
        "action": "STAY_OUT",
        "pit_lap_target": None,
        "expected_stint_end": None,
        "target_lap_time_s": None,
    }
    return SimpleNamespace(**(fields | changes))


def _signals(lap=10, **changes):
    base = rich_cadence.RichLapSignals(
        lap=lap,
        session=(2025, "Lusail", 123, "NOR"),
        total_laps=57,
        active=frozenset(),
        best_mc="STAY_OUT",
        warning_level="OK",
        neutralisation=(False, False),
        has_alerts=False,
        position=3,
        compound="MEDIUM",
        stint=1,
        tyre_life=lap,
        rainfall=False,
        pit_plan=None,
        cliff_lap=34.0,
    )
    return replace(base, **changes)


@pytest.mark.parametrize("configured", [None, "3", "4", "5"])
def test_interval_starts_at_successful_synthesis(monkeypatch, configured):
    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    if configured is None:
        monkeypatch.delenv("F1_STRAT_RICH_INTERVAL", raising=False)
    else:
        monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", configured)
    interval = rich_cadence.arcade_interval()
    assert interval == (4 if configured is None else int(configured))

    first = _signals()
    assert rich_cadence.reusable_synthesis(None, first, interval, None) is None
    synth = _hold()
    previous = rich_cadence.completed_lap(first, synth, None)
    for lap in range(11, 10 + interval):
        current = _signals(lap)
        reused = rich_cadence.reusable_synthesis(previous, current, interval, None)
        assert reused is previous
        previous = rich_cadence.completed_lap(current, synth, reused)
        assert previous.last_synthesis_lap == 10
    boundary = _signals(10 + interval)
    assert rich_cadence.reusable_synthesis(previous, boundary, interval, None) is None


@pytest.mark.parametrize("setting", ["2", "6", "invalid"])
def test_interval_is_only_validated_on_opt_in(monkeypatch, setting):
    monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", setting)
    monkeypatch.delenv("F1_STRAT_RICH_CADENCE", raising=False)
    assert rich_cadence.arcade_interval() is None
    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    with pytest.raises(ValueError, match="F1_STRAT_RICH_INTERVAL"):
        rich_cadence.arcade_interval()


@pytest.mark.parametrize(
    "changes",
    [
        {"lap": 12},
        {"lap": 10},
        {"session": (2025, "Lusail", 456, "NOR")},
        {"session": (2025, "Bahrain", 123, "NOR")},
        {"session": (2024, "Lusail", 123, "NOR")},
        {"session": (2025, "Lusail", 123, "PIA")},
        {"total_laps": 56},
        {"active": frozenset({"N30"})},
        {"best_mc": "OVERCUT"},
        {"warning_level": "MONITOR"},
        {"neutralisation": (True, False)},
        {"position": 4},
        {"compound": "HARD"},
        {"stint": 2},
        {"tyre_life": 1},
        {"rainfall": True},
        {"pit_plan": ("OVERCUT", 15, "HARD", "PIA")},
    ],
)
def test_event_or_discontinuity_forces_n31(changes):
    previous = rich_cadence.completed_lap(_signals(), _hold(), None)
    current = replace(_signals(11), **changes)
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


def test_sc_to_vsc_forces_n31_with_other_signals_unchanged():
    first = _signals(neutralisation=(True, False))
    previous = rich_cadence.completed_lap(first, _hold(), None)
    current = replace(first, lap=11, neutralisation=(True, True))
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


def test_repeated_alerts_force_n31_even_without_a_new_event():
    first = _signals(has_alerts=True)
    previous = rich_cadence.completed_lap(first, _hold(), None)
    current = replace(first, lap=11)
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


@pytest.mark.parametrize("action", ["PIT_NOW", "UNDERCUT", "OVERCUT", "ALERT"])
def test_non_hold_synthesis_is_never_reused(action):
    previous = rich_cadence.completed_lap(_signals(best_mc=action), _hold(action=action), None)
    assert rich_cadence.reusable_synthesis(previous, _signals(11, best_mc=action), 4, None) is None


def test_unchanged_mc_winner_can_still_disagree_with_cached_hold():
    previous = rich_cadence.completed_lap(_signals(best_mc="PIT_NOW"), _hold(), None)
    current = _signals(11, best_mc="PIT_NOW")
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


def test_n28_immediate_pit_forces_n31_even_if_the_mc_still_prefers_holding():
    first = _signals(pit_plan=("PIT_NOW", 10, "HARD", None))
    previous = rich_cadence.completed_lap(first, _hold(), None)
    current = replace(first, lap=11)
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


@pytest.mark.parametrize("field", ["pit_lap_target", "expected_stint_end"])
def test_reuse_stops_when_a_future_target_becomes_due(field):
    synth = _hold(**{field: 12})
    previous = rich_cadence.completed_lap(_signals(), synth, None)
    current = _signals(11)
    reused = rich_cadence.reusable_synthesis(previous, current, 4, None)
    assert reused is previous
    previous = rich_cadence.completed_lap(current, synth, reused)
    assert rich_cadence.reusable_synthesis(previous, _signals(12), 4, None) is None


@pytest.mark.parametrize(
    ("target", "cliff"), [(58, 34.0), (25, None), (25, 30.0), (33, 32.0), (50, 35.0)]
)
@pytest.mark.parametrize("field", ["expected_stint_end", "pit_lap_target"])
def test_stint_end_needs_current_feasible_evidence(target, cliff, field):
    previous = rich_cadence.completed_lap(_signals(), _hold(**{field: target}), None)
    assert rich_cadence.reusable_synthesis(previous, _signals(11, cliff_lap=cliff), 4, None) is None


def test_pace_target_must_fit_the_current_pace_interval():
    previous = rich_cadence.completed_lap(_signals(), _hold(target_lap_time_s=91.0), None)
    current = _signals(11)
    valid_pace = SimpleNamespace(ci_p10=90.0, ci_p90=91.0)
    stale_pace = SimpleNamespace(ci_p10=89.0, ci_p90=90.0)
    assert rich_cadence.reusable_synthesis(previous, current, 4, valid_pace) is previous
    assert rich_cadence.reusable_synthesis(previous, current, 4, stale_pace) is None
    assert rich_cadence.reusable_synthesis(previous, current, 4, None) is None


@pytest.fixture(scope="module")
def replay_laps():
    if not (HAS_TIRE_MODELS and (_RACE / "laps.parquet").exists() and _FEATURED.exists()):
        pytest.skip("requires local Lusail replay data and specialist model weights")

    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    replay = RaceReplayEngine(_RACE, driver_code="NOR", team="McLaren", interval_seconds=0.0)
    states = list(islice(replay.replay(), 18))
    featured = augment_featured_laps(pd.read_parquet(_FEATURED), 2025)
    return states, _scope_laps_to_gp(featured, states[11])


@pytest.fixture
def providers(monkeypatch):
    from src.agents.strategy_orchestrator import _LLMSynthesis
    from src.strategy.inference import direct_conditional, direct_models, engine

    provider = SimpleNamespace(calls=[], failures=set())

    class N31:
        def invoke(self, prompt):
            provider.calls.append(prompt)
            attempt = len(provider.calls)
            if attempt in provider.failures:
                raise RuntimeError("N31 unavailable")
            return _LLMSynthesis(
                action="STAY_OUT",
                reasoning=f"N31 synthesis {attempt}",
                contingencies=[
                    {
                        "trigger": "SC on lap 11",
                        "switch_to": "PIT_NOW",
                        "priority": "HIGH",
                        "rationale": "A neutralised lap reduces the time lost in the pits.",
                    }
                ],
                confidence=0.75,
                pace_mode="NEUTRAL",
                risk_posture="BALANCED",
            )

    class Specialist:
        def __init__(self, schema, model=None):
            self.schema = schema

        def invoke(self, messages):
            return self.schema(reasoning="Current specialist explanation")

    monkeypatch.setattr(engine, "_get_orchestrator_llm", N31)
    monkeypatch.setattr(direct_models, "_explainer", lambda: Specialist(direct_models._Explanation))
    monkeypatch.setattr(direct_conditional, "_client", Specialist)
    monkeypatch.setattr(direct_conditional, "_retrieve_regulations", lambda *_args: [])
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_STRAT_PROFILE", "rich")
    return provider


@pytest.fixture
def replay_step(replay_laps):
    from src.arcade.strategy_context import race_state_for_lap

    states, laps = replay_laps

    def step(lap):
        lap_state = states[lap - 1]
        return race_state_for_lap(lap_state, 0.5, ([], [])), laps, lap_state

    return step


def test_real_arcade_reuses_n31_and_keeps_lap_outputs_live(replay_step, providers, monkeypatch):
    from src.arcade.strategy_pipeline import run_strategy_pipeline

    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", "4")
    memory = DecisionMemory()
    assert memory.last_rich_synthesis_lap is None
    first, first_outputs = run_strategy_pipeline(*replay_step(10), memory=memory)
    memory.record(10, first)
    second, second_outputs = run_strategy_pipeline(*replay_step(11), memory=memory)

    assert len(providers.calls) == 1
    assert memory.last_rich_synthesis_lap == 10
    assert second.reasoning == first.reasoning == "N31 synthesis 1"
    assert second.confidence == first.confidence == 0.75
    assert first.contingencies[0].trigger == "SC on lap 11"
    assert second.contingencies == []
    assert second is not first
    assert second.scenario_scores != first.scenario_scores
    assert first_outputs["pit_exit"] is not None
    assert first_outputs["pit_exit"] != second_outputs["pit_exit"]
    assert first_outputs["tire_out"] != second_outputs["tire_out"]

    monkeypatch.delenv("F1_STRAT_RICH_CADENCE")
    baseline, baseline_outputs = run_strategy_pipeline(*replay_step(11), memory=memory)
    assert memory.last_rich_synthesis_lap is None
    assert baseline.reasoning == "N31 synthesis 2"
    assert second.scenario_scores == baseline.scenario_scores
    assert second_outputs["pit_exit"] == baseline_outputs["pit_exit"]


def test_trigger_failure_keeps_the_last_success_and_retries(replay_step, providers, monkeypatch):
    from src.arcade.strategy_pipeline import run_strategy_pipeline

    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", "4")
    memory = DecisionMemory()
    first, _ = run_strategy_pipeline(*replay_step(10), memory=memory)
    memory.record(10, first)
    providers.failures.add(2)

    with pytest.raises(RuntimeError, match="N31 unavailable"):
        run_strategy_pipeline(*replay_step(12), memory=memory)
    assert memory.last_rich_synthesis_lap == 10
    retry, _ = run_strategy_pipeline(*replay_step(12), memory=memory)
    assert retry.reasoning == "N31 synthesis 3"
    assert memory.last_rich_synthesis_lap == 12


def test_fast_and_other_rich_entry_points_ignore_arcade_flags(replay_step, providers, monkeypatch):
    from src.arcade.strategy_pipeline import run_strategy_pipeline
    from src.strategy.inference.engine import run_lap

    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", "5")
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "4")
    memory = DecisionMemory()
    run_strategy_pipeline(*replay_step(10), memory=memory)
    assert memory.last_rich_synthesis_lap == 10

    monkeypatch.setenv("F1_STRAT_PROFILE", "fast")
    fast_first, _ = run_strategy_pipeline(*replay_step(11), memory=memory)
    fast_second, _ = run_strategy_pipeline(*replay_step(12), memory=memory)
    assert memory.last_rich_synthesis_lap is None
    assert fast_first.reasoning == "N31 synthesis 2"
    assert fast_second.reasoning.startswith("[fast mode")

    for lap in (13, 14):
        decision, _, _ = run_lap(*replay_step(lap), profile="rich", memory=memory)
        assert decision.reasoning == f"N31 synthesis {lap - 10}"
    assert memory.last_rich_synthesis_lap is None


def test_rich_arcade_without_memory_is_always_fresh(replay_step, providers, monkeypatch):
    from src.arcade.strategy_pipeline import run_strategy_pipeline

    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    monkeypatch.setenv("F1_STRAT_RICH_INTERVAL", "5")
    for lap in (10, 11):
        decision, _ = run_strategy_pipeline(*replay_step(lap))
        assert decision.reasoning == f"N31 synthesis {lap - 9}"
