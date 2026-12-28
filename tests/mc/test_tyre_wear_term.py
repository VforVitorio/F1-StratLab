"""Price tyre wear using the actual laps spent on the old set."""

from __future__ import annotations

import numpy as np
import pytest

from src.agents.position_projection import DriverPlan, ProjectionConfig, driver_time_delta
from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

DRAWS = 4


def _config(**overrides) -> ProjectionConfig:
    """A config with every term but the tyre ones zeroed, so the charge is readable."""
    base = {
        "window_laps": 5,
        "racing_laps": 5.0,
        "fresh_gain_s": 0.25,
        "cliff_loss_s": 0.0,
        "neutralisation_saving_s": 0.0,
        "clean_air_gain_s": 0.0,
        "neutralisation_onset_rate": 0.0,
    }
    base.update(overrides)
    return ProjectionConfig(**base)


def _zeros() -> np.ndarray:
    return np.zeros(DRAWS, dtype=float)


def _no_cliff() -> np.ndarray:
    """Cliff far outside the window, so the cliff term contributes nothing."""
    return np.full(DRAWS, 99.0, dtype=float)


# ---------------------------------------------------------------------------
# The projection scorer — hermetic, so CI sees these
# ---------------------------------------------------------------------------


def test_staying_out_pays_the_wear_on_every_racing_lap():
    """A plan that never stops runs the whole window on the old set."""
    config = _config(deg_cost_s=0.4)

    delta = driver_time_delta(
        DriverPlan(name="STAY_OUT", stops_in_window=False, stop_offset_laps=0),
        _zeros(),
        _no_cliff(),
        config,
    )

    assert delta == pytest.approx(np.full(DRAWS, 5.0 * 0.4))


def test_pitting_immediately_pays_no_wear_at_all():
    """Zero laps on the old set, so the charge vanishes without needing a branch."""
    config = _config(deg_cost_s=0.4)

    delta = driver_time_delta(
        DriverPlan(name="PIT_NOW", stops_in_window=True, stop_offset_laps=0),
        _zeros(),
        _no_cliff(),
        config,
    )

    assert delta == pytest.approx(_zeros())


def test_an_overcut_pays_for_the_laps_it_waits_and_no_more():
    config = _config(deg_cost_s=0.4)

    delta = driver_time_delta(
        DriverPlan(name="OVERCUT", stops_in_window=True, stop_offset_laps=2),
        _zeros(),
        _no_cliff(),
        config,
    )

    assert delta == pytest.approx(np.full(DRAWS, 2.0 * 0.4))


def test_a_fresh_set_costs_nothing_and_is_not_the_same_as_no_reading():
    measured_zero = _config(deg_cost_s=0.0)
    no_reading = _config(deg_cost_s=None)
    plan = DriverPlan(name="PIT_NOW", stops_in_window=True, stop_offset_laps=0)

    with_zero = driver_time_delta(plan, _zeros(), _no_cliff(), measured_zero)
    without = driver_time_delta(plan, _zeros(), _no_cliff(), no_reading)

    assert with_zero == pytest.approx(_zeros())
    assert without == pytest.approx(np.full(DRAWS, -5.0 * 0.25))


def test_with_no_reading_the_scorer_is_byte_identical_to_the_old_credit():
    """The fallback is not an approximation of the previous behaviour, it IS it."""
    config = _config(deg_cost_s=None)

    for plan in (
        DriverPlan(name="STAY_OUT", stops_in_window=False, stop_offset_laps=0),
        DriverPlan(name="PIT_NOW", stops_in_window=True, stop_offset_laps=0),
        DriverPlan(name="OVERCUT", stops_in_window=True, stop_offset_laps=2),
    ):
        delta = driver_time_delta(plan, _zeros(), _no_cliff(), config)
        laps_after_stop = 0.0 if not plan.stops_in_window else 5.0 - plan.stop_offset_laps
        assert delta == pytest.approx(np.full(DRAWS, -laps_after_stop * 0.25))


def test_the_cliff_term_stacks_on_top_of_the_wear_rather_than_replacing_it():
    config = _config(deg_cost_s=0.4, cliff_loss_s=0.8)
    plan = DriverPlan(name="STAY_OUT", stops_in_window=False, stop_offset_laps=0)

    before_cliff = driver_time_delta(plan, _zeros(), _no_cliff(), config)
    past_cliff = driver_time_delta(plan, _zeros(), np.zeros(DRAWS), config)

    assert before_cliff == pytest.approx(np.full(DRAWS, 5.0 * 0.4))
    assert past_cliff == pytest.approx(np.full(DRAWS, 5.0 * 0.4 + 5.0 * 0.8))


# ---------------------------------------------------------------------------
# The legacy scorer handles states with no usable rival gaps.


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="strategy_orchestrator imports the agent stack, which loads model bundles",
)
class TestLegacyScorer:
    """Charged in seconds, before the conversion to positions."""

    def test_each_candidate_is_charged_for_its_own_old_set_laps(self):
        from src.agents.strategy_orchestrator import _tyre_term

        assert _tyre_term(0.4, old_laps=5, fresh_laps=0) == pytest.approx(-2.0)
        assert _tyre_term(0.4, old_laps=0, fresh_laps=5) == pytest.approx(0.0)
        assert _tyre_term(0.4, old_laps=2, fresh_laps=2) == pytest.approx(-0.8)

    def test_without_a_reading_it_is_the_old_fresh_credit_unchanged(self):
        from src.agents.strategy_orchestrator import FRESH_GAIN, _tyre_term

        assert _tyre_term(None, old_laps=5, fresh_laps=0) == pytest.approx(0.0)
        assert _tyre_term(None, old_laps=0, fresh_laps=5) == pytest.approx(FRESH_GAIN * 5)
        assert _tyre_term(None, old_laps=2, fresh_laps=2) == pytest.approx(FRESH_GAIN * 2)


def _rivals_with_usable_gaps() -> list[dict]:
    return [
        {"driver": "VER", "interval_to_driver_s": -2.0, "is_pitting": False},
        {"driver": "LEC", "interval_to_driver_s": 3.5, "is_pitting": False},
    ]


# ---------------------------------------------------------------------------
# Exercise the real call sites with measured wear on both scoring paths.


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="_run_mc_simulation imports the agent stack, which loads model bundles",
)
class TestTheValueReachesBothBranches:
    """One canned scenario, scored twice, differing only in the tyre reading."""

    @staticmethod
    def _score(rivals, deg_cost_s):
        from dataclasses import replace

        from src.agents.strategy_orchestrator import _run_mc_simulation
        from tests.mc.canned_outputs import canned_outputs as _canned_outputs

        pace, tire, situation, pit = _canned_outputs()
        return _run_mc_simulation(
            pace_out=pace,
            tire_out=replace(tire, deg_cost_s=deg_cost_s),
            situation_out=situation,
            pit_out=pit,
            alpha=0.5,
            rivals=rivals,
            position=5,
            laps_remaining=25,
            pit_context=None,
        )

    def test_the_legacy_branch_receives_it(self):
        """Reached whenever a caller passes no usable gaps, which two shipping builders
        do by hardcoding an empty rival list, and which `_has_usable_gaps` also forces
        whenever every rival interval is NaN."""
        without = self._score([], None)
        with_wear = self._score([], 0.4)

        assert with_wear["STAY_OUT"]["E"] < without["STAY_OUT"]["E"]

    def test_the_projection_branch_receives_it(self):
        """Reached when rivals carry usable gaps: arcade, the CLI, the eval harness."""
        rivals = _rivals_with_usable_gaps()
        without = self._score(rivals, None)
        with_wear = self._score(rivals, 0.4)

        assert with_wear["STAY_OUT"]["E"] != without["STAY_OUT"]["E"]

    def test_every_candidate_pays_at_its_own_call_site_not_just_the_helper(self):
        from src.agents.strategy_orchestrator import WINDOW_LAPS, simulate_lap_window

        deg = 0.4
        # Cliff far away and no neutralisation, so only the tyre term differs.
        kwargs = dict(cliff_i=99.0, sc_i=False, pit_i=22.0, ucut_i=False)

        def charge(strategy: str) -> float:
            """Positions the reading costs this candidate, positive = worse."""
            return simulate_lap_window(strategy, deg_cost_s=0.0, **kwargs) - simulate_lap_window(
                strategy, deg_cost_s=deg, **kwargs
            )

        from src.agents.strategy_orchestrator import POS_GAP_S

        expected = {
            "STAY_OUT": deg * WINDOW_LAPS / POS_GAP_S,
            "PIT_NOW": 0.0,
            "UNDERCUT": 0.0,
            "OVERCUT": deg * (WINDOW_LAPS // 2) / POS_GAP_S,
        }
        for strategy, want in expected.items():
            assert charge(strategy) == pytest.approx(want), strategy

    def test_under_a_neutralisation_the_overcut_runs_no_old_set_laps(self):
        from src.agents.strategy_orchestrator import simulate_lap_window

        kwargs = dict(cliff_i=99.0, sc_i=True, pit_i=22.0, ucut_i=False)

        assert simulate_lap_window("OVERCUT", deg_cost_s=0.4, **kwargs) == pytest.approx(
            simulate_lap_window("OVERCUT", deg_cost_s=0.0, **kwargs)
        )

    def test_the_neutralised_config_carries_the_reading_too(self):
        from dataclasses import replace

        from src.agents.strategy_orchestrator import _run_mc_simulation
        from tests.mc.canned_outputs import canned_outputs as _canned_outputs

        pace, tire, situation, pit = _canned_outputs()
        rivals = [
            {"driver": "VER", "interval_to_driver_s": -0.4, "is_pitting": False},
            {"driver": "LEC", "interval_to_driver_s": 0.5, "is_pitting": False},
        ]

        def score(deg_cost_s):
            return _run_mc_simulation(
                pace_out=pace,
                tire_out=replace(tire, deg_cost_s=deg_cost_s),
                situation_out=replace(situation, sc_prob_3lap=1.0),
                pit_out=pit,
                alpha=0.5,
                rivals=rivals,
                position=5,
                laps_remaining=25,
                pit_context=None,
            )

        worn = score(0.8)["STAY_OUT"]["E"]
        assert worn < score(None)["STAY_OUT"]["E"]
        assert worn < score(0.0)["STAY_OUT"]["E"]
