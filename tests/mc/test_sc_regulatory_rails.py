"""Keep Safety Car constraints consistent with the final recommendation."""

from __future__ import annotations

import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

# Importing the orchestrator pulls the sub-agent modules, which read model configs at
# import time, so this carries the same guard as the other agent-touching tests.
pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)


def _recommend_under_sc(action: str, reason: str | None):
    """Assemble a recommendation the way the no-LLM path does, with an SC deployed."""
    from src.agents.strategy_orchestrator import _assemble_recommendation
    from src.strategy.inference.no_llm import _deterministic_synthesis

    synthesis = _deterministic_synthesis(action, reason)
    mc_results = {"STAY_OUT": {"score": 0.4}, "PIT_NOW": {"score": -1.2}}
    return _assemble_recommendation(synthesis, None, mc_results, "", sc_currently_active=True)


def test_sc_in_the_last_laps_does_not_force_a_stop():
    from src.strategy.inference.no_llm import apply_guard_rails

    action, reason = apply_guard_rails(
        action="PIT_NOW",
        lap=55,
        total_laps=57,
        compound="MEDIUM",
        tyre_life=30,
        cliff_p10=99.0,
        sc_active=True,
    )
    assert action == "STAY_OUT", "the guard-rail itself changed; this test's premise is gone"
    assert "too late to pit" in (reason or "")

    rec = _recommend_under_sc(action, reason)

    assert rec.action == "STAY_OUT", (
        "an SC in the closing laps must not force a stop: Art. 55.17 guarantees the race "
        "finishes behind the SC, so pitting here is a certain loss"
    )
    assert "too late to pit" in rec.reasoning
    assert "OVERRIDE" not in rec.reasoning


def test_no_green_flag_lap_time_target_under_a_safety_car():
    from src.agents.strategy_orchestrator import _assemble_recommendation
    from src.strategy.inference.no_llm import _deterministic_synthesis

    synthesis = _deterministic_synthesis("STAY_OUT", None)
    synthesis.target_lap_time_s = 84.5  # a green-flag target
    mc_results = {"STAY_OUT": {"score": 0.4}}

    under_sc = _assemble_recommendation(synthesis, None, mc_results, "", sc_currently_active=True)
    assert under_sc.target_lap_time_s is None, (
        "a green-flag lap-time target under an SC tells the driver to break Art. 55.7"
    )

    green = _assemble_recommendation(synthesis, None, mc_results, "", sc_currently_active=False)
    assert green.target_lap_time_s == 84.5, "the target must survive when the track is green"


def test_drs_window_is_shut_on_neutralised_laps():
    from src.agents.race_situation_agent import _is_neutralised

    assert _is_neutralised("4") is True, "code 4 is the Safety Car"
    assert _is_neutralised("6") is True, "code 6 is the VSC"
    assert _is_neutralised("41") is True, "FastF1 packs codes: a lap that saw the SC at all"
    assert _is_neutralised("1") is False, "code 1 is green"
    assert _is_neutralised(None) is False, "unknown status must not fake a neutralisation"


@pytest.mark.parametrize("mc_favours_staying_out", [True, False])
def test_the_model_keeps_the_pit_decision_under_a_safety_car(mc_favours_staying_out):
    chosen = "STAY_OUT" if mc_favours_staying_out else "PIT_NOW"
    rec = _recommend_under_sc(chosen, None)
    assert rec.action == chosen, (
        "an active SC must not rewrite the chosen action; it is a strategy call that "
        "depends on stops made, laps remaining and gap behind, none of which is a rule"
    )
