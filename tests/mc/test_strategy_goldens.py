"""Pin legacy Monte Carlo values and conditional specialist routing."""

from __future__ import annotations

import pytest

from tests.conftest import skip_no_tire_models as _skip_no_models
from tests.mc.canned_outputs import canned_outputs as _canned_outputs

# Seed 42 and 500 common draws. OVERCUT includes its stop cost.
_GOLDEN_ALPHA_05 = {
    "STAY_OUT": {"E": -0.149, "P10": -0.529, "P90": 0.0, "score": -0.339},
    "PIT_NOW": {"E": -0.574, "P10": -1.332, "P90": -0.695, "score": -0.953},
    "UNDERCUT": {"E": 0.01, "P10": -1.217, "P90": 0.26, "score": -0.604},
    "OVERCUT": {"E": -1.026, "P10": -1.832, "P90": -1.195, "score": -1.429},
}


# ---------------------------------------------------------------------------
# Monte Carlo — Layer 2
# ---------------------------------------------------------------------------


@_skip_no_models
def test_mc_scores_match_the_frozen_golden():
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    result = _run_mc_simulation(pace, tire, situation, pit, alpha=0.5)
    assert result == _GOLDEN_ALPHA_05


@_skip_no_models
def test_mc_is_deterministic_across_calls():
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    first = _run_mc_simulation(pace, tire, situation, pit, alpha=0.5)
    second = _run_mc_simulation(pace, tire, situation, pit, alpha=0.5)
    assert first == second


@_skip_no_models
def test_alpha_1_reduces_score_to_expected_value():
    """score = alpha*E + (1-alpha)*P10, so alpha=1 must collapse score to E."""
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    result = _run_mc_simulation(pace, tire, situation, pit, alpha=1.0)
    for strategy, scores in result.items():
        assert scores["score"] == pytest.approx(scores["E"]), strategy


@_skip_no_models
def test_alpha_0_reduces_score_to_p10():
    """alpha=0 must collapse score to the worst-case P10 (pure risk aversion)."""
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    result = _run_mc_simulation(pace, tire, situation, pit, alpha=0.0)
    for strategy, scores in result.items():
        assert scores["score"] == pytest.approx(scores["P10"]), strategy


@_skip_no_models
def test_mc_pit_out_none_falls_back_to_conservative_prior():
    from dataclasses import replace

    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    prior = replace(
        pit, stop_duration_p05=2.2, stop_duration_p50=2.8, stop_duration_p95=3.8, undercut_prob=0.5
    )
    expected = _run_mc_simulation(pace, tire, situation, prior, alpha=0.5)
    assert _run_mc_simulation(pace, tire, situation, None, alpha=0.5) == expected


# ---------------------------------------------------------------------------
# MoE routing — Layer 1 (_decide_agents_to_call decides N28 + N30 only)
# ---------------------------------------------------------------------------


@_skip_no_models
@pytest.mark.parametrize(
    "tire_warning,sc_prob,alerts,sc_active,expected",
    [
        # quiet lap: no conditional agent fires
        ("OK", 0.05, [], False, set()),
        # near-cliff tyre → pit agent, which drags in the regulation check
        ("PIT_SOON", 0.05, [], False, {"N28", "N30"}),
        # high SC probability → regulation check only
        ("OK", 0.90, [], False, {"N30"}),
        # radio PROBLEM → unplanned-stop risk → pit + regulation
        ("OK", 0.05, [{"intent": "PROBLEM"}], False, {"N28", "N30"}),
        # RCM red-flag ruling (event_type) → FIA-facing → regulation only. Radio
        # transcripts only ever carry PROBLEM/WARNING intents (never a PENALTY
        # intent), so penalty/red-flag rulings reach the orchestrator as RCM
        # alerts with an event_type — the routing now keys on that (NR-04, #398).
        ("OK", 0.05, [{"event_type": "RED_FLAG"}], False, {"N30"}),
        # SC physically deployed (RCM-confirmed) → force pit + regulation
        ("OK", 0.05, [], True, {"N28", "N30"}),
    ],
)
def test_routing_truth_table(tire_warning, sc_prob, alerts, sc_active, expected):
    from src.agents.strategy_orchestrator import _decide_agents_to_call

    active = _decide_agents_to_call(tire_warning, sc_prob, alerts, sc_active)
    assert set(active) == expected
