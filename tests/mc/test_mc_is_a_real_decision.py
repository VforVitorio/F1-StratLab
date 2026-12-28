"""Check candidate reachability and scoring invariants in both Monte Carlo paths."""

from __future__ import annotations

import itertools
from collections import Counter

import numpy as np
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)

STRATEGIES = ("STAY_OUT", "PIT_NOW", "UNDERCUT", "OVERCUT")

# A sweep of race states that actually occur. `pit_i` spans N15's real distribution
# (~2.2-3.8 s) plus a slow stop and a disaster; `cliff_i` spans fresh tyres to falling off.
_CLIFFS = (0, 1, 3, 5, 10, 20, 50, 99)
_PITS = (2.2, 2.8, 3.8, 6.0, 11.0)
_STATES = tuple(itertools.product(_CLIFFS, (True, False), _PITS, (True, False)))


def _score(strategy: str, state: tuple):
    from src.agents.strategy_orchestrator import simulate_lap_window

    cliff_i, sc_i, pit_i, ucut_i = state
    return simulate_lap_window(strategy, cliff_i=cliff_i, sc_i=sc_i, pit_i=pit_i, ucut_i=ucut_i)


def _argmax(state: tuple) -> str:
    from src.agents.strategy_orchestrator import best_mc_candidate

    return best_mc_candidate({s: {"score": _score(s, state)} for s in STRATEGIES})


# ---------------------------------------------------------------------------
# Legacy path — seconds, no rivals. Frozen behaviour, still swept.
# ---------------------------------------------------------------------------


def test_no_strategy_wins_almost_everything():
    wins = Counter(_argmax(state) for state in _STATES)
    top, count = wins.most_common(1)[0]
    share = count / len(_STATES)
    assert share < 0.85, (
        f"{top} is the argmax on {share:.1%} of race states ({count}/{len(_STATES)}); "
        f"a candidate that dominates this hard is being scored on different terms than "
        f"the rest. Full tally: {dict(wins)}"
    )


def test_staying_out_is_reachable():
    assert any(_argmax(state) == "STAY_OUT" for state in _STATES), (
        "STAY_OUT is never the argmax across the whole state sweep: the model can never "
        "recommend staying out, whatever the race is doing"
    )


def test_every_strategy_that_pits_pays_for_the_stop():
    fast = (99, True, 2.2, False)
    slow = (99, True, 11.0, False)
    for strategy in ("PIT_NOW", "UNDERCUT", "OVERCUT"):
        assert _score(strategy, slow) < _score(strategy, fast), (
            f"{strategy} scores the same with a 2.2 s stop and an 11.0 s one, so it is "
            f"not paying for the pit stop it makes"
        )


# ---------------------------------------------------------------------------
# Projection path — positions, real rivals
# ---------------------------------------------------------------------------

_DRAWS = 200
_GAPS_AHEAD = (-1.2, -4.5, -15.0)
_GAPS_BEHIND = (1.5, 8.0, 26.0)
_PROJECTION_STATES = tuple(
    itertools.product(
        _GAPS_AHEAD,
        _GAPS_BEHIND,
        (True, False),  # a car ahead is serving its stop right now
        (1.0, 6.0, 20.0),  # laps to the cliff
        (True, False),  # neutralisation in the window
        (True, False),  # we still owe the mandatory stop
        (2.4, 3.6, 9.0),  # physical stop seconds
    )
)


def _projection_scores(
    state: tuple,
    gp_name: str | None = None,
    rival_stop_pending: dict | None = None,
    draws: tuple[np.ndarray, np.ndarray] | None = None,
) -> dict:
    from src.agents.strategy_orchestrator import _run_projection_mc

    gap_ahead, gap_behind, ahead_pitting, cliff, neutralised, owes_stop, stop_s = state
    rivals = [
        {"driver": "A", "interval_to_driver_s": gap_ahead, "is_pitting": ahead_pitting},
        {"driver": "B", "interval_to_driver_s": gap_behind, "is_pitting": False},
        {"driver": "C", "interval_to_driver_s": gap_behind + 18.0, "is_pitting": False},
    ]
    return _run_projection_mc(
        rivals=rivals,
        position=2,
        laps_remaining=22,
        pit_context={
            "gp_name": gp_name,
            "traversal_s": 21.0,
            "mandatory_stop_pending": owes_stop,
            # No neutralisation_rate override: with no circuit the layer falls
            # back to the pooled measurement anyway, and pinning it here meant a
            # named circuit silently kept the pooled hazard instead of its own.
            "rival_stop_pending": (
                {"B": False, "C": False} if rival_stop_pending is None else rival_stop_pending
            ),
            "rival_pit_loss_s": 23.8,
        },
        cliff_s=np.full(_DRAWS, cliff) if draws is None else draws[1],
        sc_s=np.full(_DRAWS, neutralised),
        pit_s=np.full(_DRAWS, stop_s) if draws is None else draws[0],
        ucut_s=(np.arange(_DRAWS) % 2 == 0),
        alpha=0.5,
        neutralisation_saving_s=8.0,
    )


def _projection_argmax(scores: dict) -> str:
    from src.agents.strategy_orchestrator import best_mc_candidate

    return best_mc_candidate(scores)


@pytest.fixture(scope="module")
def projection_sweep() -> list[dict]:
    return [_projection_scores(state) for state in _PROJECTION_STATES]


def test_no_projected_candidate_wins_almost_everything(projection_sweep):
    wins = Counter(_projection_argmax(scores) for scores in projection_sweep)
    top, count = wins.most_common(1)[0]
    share = count / len(projection_sweep)
    assert share < 0.85, f"{top} takes {share:.1%} of the projection sweep: {dict(wins)}"


def test_staying_out_and_pitting_are_both_reachable_on_the_projection(projection_sweep):
    wins = Counter(_projection_argmax(scores) for scores in projection_sweep)
    assert wins["STAY_OUT"] > 0, f"STAY_OUT never wins on the projection: {dict(wins)}"
    assert wins["PIT_NOW"] > 0, f"PIT_NOW never wins on the projection: {dict(wins)}"


def test_an_undercut_without_a_target_is_ineligible_and_never_scored(projection_sweep):
    """#434's sentinel, dead: no target means no number at all, never a 0.5 coin flip."""
    ineligible = [s for s in projection_sweep if not s["UNDERCUT"]["eligible"]]
    assert ineligible, "the sweep must contain states with no reachable undercut target"
    for scores in ineligible:
        assert scores["UNDERCUT"]["score"] is None
        assert scores["UNDERCUT"]["target"] is None
        assert _projection_argmax(scores) != "UNDERCUT"


def test_an_eligible_undercut_names_the_car_it_is_attacking(projection_sweep):
    eligible = [s for s in projection_sweep if s["UNDERCUT"]["eligible"]]
    assert eligible, "the sweep must contain reachable undercut targets"
    for scores in eligible:
        assert scores["UNDERCUT"]["target"] == "A"
        assert scores["UNDERCUT"]["score"] is not None


def test_an_overcut_is_only_offered_when_a_car_ahead_is_in_the_pit_lane(projection_sweep):
    for state, scores in zip(_PROJECTION_STATES, projection_sweep, strict=True):
        _, _, ahead_pitting, *_ = state
        overcut = scores["OVERCUT"]
        assert overcut["eligible"] is ahead_pitting, state
        if ahead_pitting:
            assert overcut["target"] == "A"
            assert overcut["score"] is not None
        else:
            assert overcut["target"] is None
            assert overcut["score"] is None


# ---------------------------------------------------------------------------
# Why a strategist delays a stop, and where it actually pays
#
# An overcut IS a pit stop, taken one lap later. Both candidates pay the same pit
# lane, so the overcut forfeits exactly one lap of fresh rubber and buys one lap
# of running on. It pays only if that lap was worth more than the rubber, and two
# measured quantities say whether it was: the circuit's clean-air gain, and its
# neutralisation hazard times what a neutralised stop saves.
#
# So "can the overcut win?" is not a yes or no about the code. It is arithmetic
# per circuit, and the tests below assert it in both directions — because a
# version that credited either term everywhere would pass a one-sided check.
# ---------------------------------------------------------------------------

# Suzuka measures the largest clean-air gain in the sample and Monza one of the
# smallest, and neither was chosen for that: they are the archetypal
# high-downforce and slipstream circuits, and the measurement independently put
# them at the two ends.
DIRTY_AIR_EXPENSIVE = "Suzuka"
TOW_MATTERS = "Monza"
# Melbourne holds the two terms apart. Its clean-air gain is +0.008 s, which is
# nothing, but it throws more neutralisations per lap than any circuit measured.
# An overcut paying there can only be the waiting term, so this case fails the
# moment the two are conflated or one of them is dropped.
SAFETY_CARS_LIKELY = "Melbourne"


def _live_racing_states() -> list[tuple]:
    live = [s for s in _PROJECTION_STATES if s[2] and abs(s[0]) <= 2.0 and not s[4]]
    assert live, "the sweep must contain a car pitting from inside the dirty-air band"
    return live


@pytest.fixture(scope="module")
def suzuka_scores():
    return [_projection_scores(state, DIRTY_AIR_EXPENSIVE) for state in _live_racing_states()]


def _overcut_minus_plain_stop(scores: list[dict]) -> list[float]:
    return [
        s["OVERCUT"]["score"] - s["PIT_NOW"]["score"]
        for s in scores
        if s["OVERCUT"]["score"] is not None
    ]


def test_the_overcut_beats_a_plain_stop_where_dirty_air_is_expensive(suzuka_scores):
    """At Suzuka the lap in clean air outweighs the lap of fresh rubber it costs."""
    margins = _overcut_minus_plain_stop(suzuka_scores)
    assert max(margins) > 0, (
        f"the overcut never scores above a plain stop at {DIRTY_AIR_EXPENSIVE}, where "
        f"clean air measures more than a lap of fresh rubber is worth"
    )
    assert min(margins) >= 0, (
        f"the overcut scores BELOW a plain stop somewhere at {DIRTY_AIR_EXPENSIVE}: the "
        f"clean-air term cannot be reaching every draw"
    )


def test_the_overcut_beats_a_plain_stop_on_safety_car_odds_alone():
    margins = _overcut_minus_plain_stop(
        [_projection_scores(state, SAFETY_CARS_LIKELY) for state in _live_racing_states()]
    )
    assert max(margins) > 0, (
        f"the overcut never scores above a plain stop at {SAFETY_CARS_LIKELY}, whose "
        f"clean-air gain is nil but whose onset hazard is the highest measured: the "
        f"waiting term is not being priced"
    )


def test_the_overcut_loses_to_a_plain_stop_where_the_tow_is_worth_more():
    margins = _overcut_minus_plain_stop(
        [_projection_scores(state, TOW_MATTERS) for state in _live_racing_states()]
    )
    assert max(margins) <= 0, (
        f"the overcut scores above a plain stop at {TOW_MATTERS}, where the measured "
        f"clean-air gain is at or below zero: a term is being applied without its circuit"
    )
    assert min(margins) < 0, (
        f"the overcut and a plain stop are indistinguishable at {TOW_MATTERS}: the lap "
        f"of fresh rubber it gives up is not being charged"
    )


def test_the_overcut_is_reachable_as_the_final_answer(suzuka_scores):
    """Beating PIT_NOW is not enough — it has to be able to win outright."""
    winners = [_projection_argmax(scores) for scores in suzuka_scores]
    assert "OVERCUT" in winners, (
        f"OVERCUT is never the argmax at {DIRTY_AIR_EXPENSIVE}: it can out-score a plain "
        f"stop but never becomes the recommendation"
    )


def test_a_slower_stop_is_worse_for_every_projected_candidate_that_pits():
    fast = (-4.5, 8.0, False, 20.0, False, True, 2.4)
    slow = (-4.5, 8.0, False, 20.0, False, True, 11.0)
    fast_scores, slow_scores = _projection_scores(fast), _projection_scores(slow)
    for name in ("PIT_NOW", "UNDERCUT"):
        if fast_scores[name]["score"] is None or slow_scores[name]["score"] is None:
            continue
        assert slow_scores[name]["score"] <= fast_scores[name]["score"], (
            f"{name} does not get worse with a slower stop on the projection path"
        )


def test_the_race_finishing_behind_the_safety_car_favours_staying_out():
    from src.agents.strategy_orchestrator import _run_projection_mc

    rivals = [
        {"driver": "B", "interval_to_driver_s": 1.2, "is_pitting": False},
        {"driver": "C", "interval_to_driver_s": 3.0, "is_pitting": False},
    ]
    scores = _run_projection_mc(
        rivals=rivals,
        position=1,
        laps_remaining=1,
        pit_context={
            "traversal_s": 21.0,
            "mandatory_stop_pending": False,
            "neutralisation_rate": 0.0179,
            "racing_laps_neutralised": 0.0,
            "rival_stop_pending": {"B": False, "C": False},
            "rival_pit_loss_s": 23.8,
        },
        cliff_s=np.full(_DRAWS, 2.0),
        sc_s=np.full(_DRAWS, True),
        pit_s=np.full(_DRAWS, 2.8),
        ucut_s=np.zeros(_DRAWS, dtype=bool),
        alpha=0.5,
        neutralisation_saving_s=8.0,
    )
    assert _projection_argmax(scores) == "STAY_OUT"
    assert scores["STAY_OUT"]["score"] > scores["PIT_NOW"]["score"]


def test_the_legacy_path_is_taken_whenever_the_rivals_list_is_falsy():
    from src.agents.strategy_orchestrator import _run_mc_simulation
    from tests.mc.canned_outputs import canned_outputs as _canned_outputs

    pace, tire, situation, pit = _canned_outputs()
    baseline = _run_mc_simulation(pace, tire, situation, pit, alpha=0.5)
    for falsy in (None, [], ()):
        assert _run_mc_simulation(pace, tire, situation, pit, alpha=0.5, rivals=falsy) == baseline


def test_an_undercut_earns_nothing_under_a_neutralisation():
    racing = _projection_scores((-1.2, 8.0, False, 20.0, False, True, 2.4))
    neutralised = _projection_scores((-1.2, 8.0, False, 20.0, True, True, 2.4))

    assert racing["UNDERCUT"]["score"] > racing["PIT_NOW"]["score"]
    assert neutralised["UNDERCUT"]["score"] == pytest.approx(
        neutralised["PIT_NOW"]["score"], abs=1e-9
    )


def test_the_window_cannot_outlast_the_race():
    """With one lap left, the measured neutralised window must be capped."""
    from src.agents.strategy_orchestrator import _run_projection_mc

    rivals = [
        {"driver": "B", "interval_to_driver_s": 1.2, "is_pitting": False},
        {"driver": "C", "interval_to_driver_s": 3.0, "is_pitting": False},
    ]

    def _scores(laps_remaining: int) -> dict:
        return _run_projection_mc(
            rivals=rivals,
            position=1,
            laps_remaining=laps_remaining,
            pit_context={
                "traversal_s": 21.0,
                "mandatory_stop_pending": False,
                "neutralisation_rate": 0.0179,
                "rival_stop_pending": {"B": False, "C": False},
                "rival_pit_loss_s": 23.8,
            },
            cliff_s=np.full(_DRAWS, 2.0),
            sc_s=np.full(_DRAWS, True),
            pit_s=np.full(_DRAWS, 2.8),
            ucut_s=np.zeros(_DRAWS, dtype=bool),
            alpha=0.5,
            neutralisation_saving_s=8.0,
        )

    endgame = _scores(1)
    assert _projection_argmax(endgame) == "STAY_OUT"
    assert endgame["STAY_OUT"]["score"] > endgame["PIT_NOW"]["score"]


def test_the_racing_lap_clamp_only_fires_near_the_flag():
    """Zero remaining laps represents unknown race distance."""
    from src.agents.strategy_orchestrator import _bounded_by_race_end

    assert _bounded_by_race_end(5.0, 30) == 5.0
    assert _bounded_by_race_end(5.0, 3) == 3.0
    assert _bounded_by_race_end(2.61, 1) == 1.0
    assert _bounded_by_race_end(2.61, 0) == 2.61


def test_the_named_target_is_the_car_we_will_be_racing_not_the_first_in_the_list():
    from src.agents.strategy_orchestrator import _run_projection_mc

    rivals = [
        # Listed first, but it has already stopped, so it keeps gaining on us.
        {"driver": "GONE", "interval_to_driver_s": -1.0, "is_pitting": False},
        # Listed second and further away, but it still owes the stop we are
        # about to take, so after both cycles it is right next to us.
        {"driver": "RACING_US", "interval_to_driver_s": -3.5, "is_pitting": False},
    ]
    scores = _run_projection_mc(
        rivals=rivals,
        position=3,
        laps_remaining=25,
        pit_context={
            "traversal_s": 21.0,
            "mandatory_stop_pending": True,
            "neutralisation_rate": 0.0179,
            "rival_stop_pending": {"GONE": False, "RACING_US": True},
            "rival_pit_loss_s": 23.8,
        },
        cliff_s=np.full(_DRAWS, 8.0),
        sc_s=np.zeros(_DRAWS, dtype=bool),
        pit_s=np.full(_DRAWS, 2.8),
        ucut_s=np.zeros(_DRAWS, dtype=bool),
        alpha=0.5,
        neutralisation_saving_s=8.0,
    )
    assert scores["UNDERCUT"]["eligible"]
    assert scores["UNDERCUT"]["target"] == "RACING_US"


# ---------------------------------------------------------------------------
# The tie-break is a stated rule, not an accident of dict order (#645)
# ---------------------------------------------------------------------------


def test_an_exact_tie_is_broken_by_the_stated_precedence_not_by_dict_order():
    from src.agents.strategy_orchestrator import best_mc_candidate

    stay_first = {"STAY_OUT": {"score": 0.0}, "PIT_NOW": {"score": 0.0}}
    pit_first = {"PIT_NOW": {"score": 0.0}, "STAY_OUT": {"score": 0.0}}

    assert best_mc_candidate(stay_first) == best_mc_candidate(pit_first)
    assert best_mc_candidate(pit_first) == "STAY_OUT", (
        "a genuine tie must resolve conservatively: staying out is recoverable "
        "next lap, a stop is not"
    )


def test_the_margin_distinguishes_a_tie_from_a_clear_preference():
    from src.agents.strategy_orchestrator import mc_decision_margin

    tie = {"STAY_OUT": {"score": 0.0}, "PIT_NOW": {"score": 0.0}}
    clear = {"STAY_OUT": {"score": 1.0}, "PIT_NOW": {"score": 0.4}}

    assert mc_decision_margin(tie) == 0.0
    assert mc_decision_margin(clear) == pytest.approx(0.6)


def test_the_margin_is_None_rather_than_zero_when_there_is_no_contest():
    from src.agents.strategy_orchestrator import mc_decision_margin

    assert mc_decision_margin({"STAY_OUT": {"score": 1.0}}) is None
    assert mc_decision_margin({"STAY_OUT": {"score": 1.0}, "PIT_NOW": {"score": None}}) is None


# ---------------------------------------------------------------------------
# The distribution itself — the layer's two structural blind spots
#
# Everything above varies the STATE and holds the draws identical, so a
# candidate whose distribution has collapsed into a point mass scores exactly
# as a healthy one does and no assertion notices. And every state above runs
# the all-settled obligation map, in which a rival who still owes their stop
# never appears. These two sections close those gaps.
# ---------------------------------------------------------------------------

# A rival gap inside this support is what makes different draws land
# differently; outside it the projection is a point mass no matter how the
# draws vary, which is correct behaviour and not a defect.
_PIT_SUPPORT = (2.2, 3.2, 4.4)
# A cliff straddling the five-lap window, so the tyre term is live rather than
# clipped to zero on every draw.
_CLIFF_STRADDLING_THE_WINDOW = (1.5, 3.0, 4.5)


def _sampled_projection_draws(n: int = _DRAWS, seed: int = 42):
    """Genuinely varying (pit, cliff) draws for the projection path."""
    rng = np.random.default_rng(seed)
    return (
        rng.triangular(*_PIT_SUPPORT, n),
        rng.triangular(*_CLIFF_STRADDLING_THE_WINDOW, n),
    )


# Pit losses cross the same rival for both candidates after terminal netting.
_PIT_LOSS_CROSSING_STATE = (-3.0, 5.2, False, 6.0, False, True, 3.2)

# A whole car crossing the threshold moves the payoff by a full position. The
# margin channel is capped at 0.3 by MARGIN_CLIP_S and in practice contributes
# ~0.1, so requiring more than half a position is what separates "the liability
# actually varied" from "a tie-break wobbled".
_A_WHOLE_CAR = 0.5


def _spread(cell: dict) -> float:
    return cell["P90"] - cell["P10"]


@pytest.mark.parametrize("candidate", ["STAY_OUT", "PIT_NOW"])
def test_the_projection_spreads_when_a_rival_sits_inside_the_pit_loss_support(candidate):
    """Require a whole-car effect so a capped margin alone cannot satisfy the spread."""
    cell = _projection_scores(_PIT_LOSS_CROSSING_STATE, draws=_sampled_projection_draws())[
        candidate
    ]
    assert cell["eligible"]
    # A whole car, not a tie-break wobble. Asserting only `> 0` would stay green
    # on the capped margin term alone, so the test would pass through a mechanism
    # its own name disclaims.
    assert _spread(cell) > _A_WHOLE_CAR, (
        f"{candidate} lost the crossing this test exists to observe: "
        f"E={cell['E']} P10={cell['P10']} P90={cell['P90']}"
    )


def test_identical_draws_still_collapse_the_spread():
    state = (-3.0, 2.5, False, 6.0, False, True, 3.2)
    scores = _projection_scores(state)

    assert scores["STAY_OUT"]["P90"] == scores["STAY_OUT"]["P10"]


@pytest.mark.parametrize("pending", [True, False, None])
def test_the_layer_scores_every_rival_obligation_state(pending):
    state = (-3.0, 2.5, False, 6.0, False, True, 3.2)
    scores = _projection_scores(
        state, rival_stop_pending={"A": pending, "B": pending, "C": pending}
    )

    live = [cell["score"] for cell in scores.values() if cell["score"] is not None]
    assert live, "every obligation state must leave at least one scoreable candidate"
    assert all(np.isfinite(score) for score in live)


def test_a_pending_rival_obligation_changes_the_score_it_is_supposed_to_change():
    state = (-3.0, 2.5, False, 6.0, False, True, 3.2)
    settled = _projection_scores(state, rival_stop_pending={"B": False, "C": False})
    pending = _projection_scores(state, rival_stop_pending={"B": True, "C": True})

    assert settled["STAY_OUT"]["score"] != pending["STAY_OUT"]["score"], (
        "a rival who still owes their stop must not score the same as one who has taken it"
    )
