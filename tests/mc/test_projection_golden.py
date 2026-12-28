"""Pin seeded projection scores and the draw vector shared with PIT EXIT."""

from __future__ import annotations

import numpy as np
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS
from tests.mc.canned_outputs import canned_outputs as _canned_outputs

# FAR sits inside the sampled pit-loss support. AHEAD owes its stop.
_RIVALS = [
    {"driver": "AHEAD", "interval_to_driver_s": -2.4, "is_pitting": False},
    {"driver": "BEHIND", "interval_to_driver_s": 4.6, "is_pitting": False},
    {"driver": "FAR", "interval_to_driver_s": 22.6, "is_pitting": False},
]

# AHEAD still owes its stop, and that is the point of the entry: the race-end
# netting only does anything when at least one rival carries an outstanding
# obligation. An all-settled map would leave the branch that changed in #726
# unpinned by the only golden that covers this path.
_PIT_CONTEXT = {
    "gp_name": None,
    "traversal_s": 21.0,
    "mandatory_stop_pending": True,
    "rival_stop_pending": {"AHEAD": True, "BEHIND": False, "FAR": False},
    "rival_pit_loss_s": 23.8,
}

_GOLDEN_PROJECTION_ALPHA_05 = {
    # STAY_OUT moved when the 2023 Spanish GP duplicate left the dataset: E 1.276 -> 1.28,
    # score 1.288 -> 1.29. The other three candidates are identical to the digit. The race
    # was in the featured files and the raw tree twice, so the per-circuit and per-team
    # aggregates the projection reads were computed over one weekend counted double; this
    # is the same correction that moved the published sample from 1,810 stops to 1,768.
    "STAY_OUT": {
        "E": 1.28,
        "P10": 1.3,
        "P90": 1.3,
        "score": 1.29,
        "eligible": True,
        "target": None,
    },
    "PIT_NOW": {
        "E": 0.678,
        "P10": 0.0,
        "P90": 1.056,
        "score": 0.339,
        "eligible": True,
        "target": None,
    },
    "UNDERCUT": {
        "E": 1.21,
        "P10": 0.0,
        "P90": 2.049,
        "score": 0.605,
        "eligible": True,
        "target": "AHEAD",
    },
    "OVERCUT": {
        "E": None,
        "P10": None,
        "P90": None,
        "score": None,
        "eligible": False,
        "target": None,
    },
}


def _projection_scores(alpha: float = 0.5, *, capture: dict | None = None) -> dict:
    """Score the frozen state through the real production entry point."""
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    return _run_mc_simulation(
        pace,
        tire,
        situation,
        pit,
        alpha=alpha,
        rivals=_RIVALS,
        position=4,
        laps_remaining=22,
        pit_context=_PIT_CONTEXT,
        capture=capture,
    )


# ---------------------------------------------------------------------------
# Values — needs the model weights the canned outputs are shaped against
# ---------------------------------------------------------------------------

pytestmark_values = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)


@pytestmark_values
def test_projection_scores_match_the_frozen_golden():
    assert _projection_scores() == _GOLDEN_PROJECTION_ALPHA_05


@pytestmark_values
def test_the_projection_is_deterministic_across_calls():
    assert _projection_scores() == _projection_scores()


@pytestmark_values
@pytest.mark.parametrize(("alpha", "key"), [(1.0, "E"), (0.0, "P10")])
def test_alpha_collapses_the_score_onto_a_single_quantile(alpha, key):
    """Alpha 1 is pure expected value, alpha 0 is pure worst case."""
    for name, cell in _projection_scores(alpha=alpha).items():
        if cell["score"] is None:
            continue
        assert cell["score"] == pytest.approx(cell[key]), name


# ---------------------------------------------------------------------------
# Rejoin estimates reuse the candidate scorer's sampled pit loss.


@pytestmark_values
def test_the_capture_never_reaches_the_scored_return():
    watched: dict = {}
    with_capture = _projection_scores(capture=watched)
    without = _projection_scores()

    assert with_capture == without, "passing a capture moved the scores"
    assert set(without) == {"STAY_OUT", "PIT_NOW", "UNDERCUT", "OVERCUT"}, (
        f"the capture leaked into the scored dict: {sorted(without)}"
    )
    assert watched, "the projection path deposited nothing"
    assert set(watched) == {"pit_loss_s", "rival_states", "current_position"}


@pytestmark_values
def test_the_readout_prices_the_stop_the_candidates_were_scored_on(monkeypatch):
    from src.agents import position_projection

    seen = {}
    project = position_projection.project_positions

    def track_projection(rivals, plan, config, pit_loss, cliff, *, stop_is_neutralised):
        key = (plan.name, stop_is_neutralised)
        assert key not in seen
        seen[key] = (pit_loss.copy(), cliff.copy())
        return project(
            rivals, plan, config, pit_loss, cliff, stop_is_neutralised=stop_is_neutralised
        )

    monkeypatch.setattr(position_projection, "project_positions", track_projection)
    watched = {}
    scores = _projection_scores(capture=watched)

    eligible = {name for name, result in scores.items() if result["eligible"]}
    assert eligible == {"STAY_OUT", "PIT_NOW", "UNDERCUT"}
    assert set(seen) == {(name, neutralised) for name in eligible for neutralised in (False, True)}
    reference_cliff = seen["PIT_NOW", False][1]
    losses = watched["pit_loss_s"]
    assert losses.shape == reference_cliff.shape == (500,)
    for (name, neutralised), (pit_loss, cliff) in seen.items():
        np.testing.assert_array_equal(
            losses, pit_loss, err_msg=f"{name}, neutralised={neutralised}"
        )
        np.testing.assert_array_equal(reference_cliff, cliff, err_msg=name)

    _, _, _, pit = _canned_outputs()
    traversal = _PIT_CONTEXT["traversal_s"]
    assert losses.min() >= traversal + pit.stop_duration_p05
    assert losses.max() <= traversal + pit.stop_duration_p95
    assert losses.std() > 0.05
    assert (
        position_projection.project_rejoin(
            watched["rival_states"], losses, watched["current_position"]
        )
        is not None
    )


@pytestmark_values
def test_the_legacy_path_deposits_nothing():
    from src.agents.strategy_orchestrator import _run_mc_simulation

    pace, tire, situation, pit = _canned_outputs()
    watched: dict = {}
    _run_mc_simulation(
        pace,
        tire,
        situation,
        pit,
        alpha=0.5,
        rivals=[],
        position=4,
        laps_remaining=22,
        pit_context=_PIT_CONTEXT,
        capture=watched,
    )
    assert watched == {}, f"the legacy path deposited {sorted(watched)}"
