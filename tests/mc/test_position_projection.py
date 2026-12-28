"""Check projection arithmetic, pit exit geometry and measured rejoin accuracy."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from src.agents.position_projection import (
    DriverPlan,
    ProjectionConfig,
    RivalState,
    driver_time_delta,
    future_neutralisation_probability,
    overcut_targets,
    payoff,
    project_positions,
    rank_targets,
    undercut_targets,
)
from src.strategy.eval.projection import measure_projection_ground_truth

ROOT = Path(__file__).parent.parent.parent

_HAS_RAW = (ROOT / "data" / "raw" / "2024").is_dir()
_skip_no_raw = pytest.mark.skipif(
    not _HAS_RAW,
    reason="data/raw/ not present (CI runner without the HF dataset)",
)

# Frozen from the measurement below, re-taken 2026-08-06 on the de-duplicated
# dataset: green-flag stops score 86.3% within one position over n=1768 across
# 2023-2025, which is what `measure_projection_ground_truth` defaults to. The
# threshold sits under the measured value with room for data churn, but far above
# what a broken projection could reach — a flipped sign or a dropped rival
# collapses this to near zero.
#
# The sample floor tracks the DEFAULT season scope, not the published headline.
# The published figure moved to 2025 alone (86.1% over n=552) on the same day;
# if the default here ever follows it, this floor has to come down with it or the
# guard fails for the right reason and the wrong one at once.
MIN_WITHIN_ONE = 0.80
MIN_GROUND_TRUTH_SAMPLE = 1500

NO_STOP = DriverPlan("STAY_OUT", stops_in_window=False)
STOP_NOW = DriverPlan("PIT_NOW", stops_in_window=True, stop_offset_laps=0)


def _draws(pit_loss: float, cliff: float = 99.0, n: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """One or more identical draws, for tests that care about geometry not sampling."""
    return np.full(n, pit_loss), np.full(n, cliff)


def _sampled_draws(
    pit_loss: tuple[float, float, float],
    cliff: tuple[float, float, float],
    n: int = 500,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate reproducible draws whose support crosses a rival's gap."""
    rng = np.random.default_rng(seed)
    return rng.triangular(*pit_loss, n), rng.triangular(*cliff, n)


def _flat_config(**overrides) -> ProjectionConfig:
    """Config with the tyre terms switched off, isolating the gap geometry."""
    settings = {
        "window_laps": 2,
        "racing_laps": 2.0,
        "fresh_gain_s": 0.0,
        "cliff_loss_s": 0.0,
        "neutralisation_saving_s": 0.0,
    }
    settings.update(overrides)
    return ProjectionConfig(**settings)


# ---------------------------------------------------------------------------
# The sign convention — pinned, because a docstring that lied about one already
# cost this project a bug
# ---------------------------------------------------------------------------


def test_a_negative_gap_means_the_rival_is_ahead():
    ahead = RivalState("VER", gap_s=-2.5)
    behind = RivalState("HAM", gap_s=2.5)
    assert ahead.is_ahead and ahead.gap_ahead_s == 2.5
    assert not behind.is_ahead and behind.gap_ahead_s is None


def test_our_current_position_is_one_plus_the_cars_ahead():
    rivals = [RivalState("A", -10.0), RivalState("B", -3.0), RivalState("C", 4.0)]
    pit_loss, cliff = _draws(0.0)
    result = project_positions(rivals, NO_STOP, _flat_config(), pit_loss, cliff)
    assert result.positions[0] == 3.0


def test_losing_time_never_gains_a_position():
    rivals = [RivalState("A", -10.0), RivalState("B", 4.0), RivalState("C", 30.0)]
    cliff = np.full(1, 99.0)
    positions = [
        project_positions(rivals, STOP_NOW, _flat_config(), np.full(1, loss), cliff).positions[0]
        for loss in (0.0, 5.0, 20.0, 40.0)
    ]
    assert positions == sorted(positions), (
        f"position must not improve as the loss grows: {positions}"
    )


# ---------------------------------------------------------------------------
# Rejoining into traffic — the case the old scoring could not express
# ---------------------------------------------------------------------------


def test_a_car_close_behind_ends_up_ahead_after_a_pit_stop():
    # Nobody ahead, one car 3 s behind: staying out keeps the lead, stopping for
    # 22 s hands it over. No special case models this — the gap simply crosses.
    rivals = [RivalState("CHASER", gap_s=3.0), RivalState("DISTANT", gap_s=40.0)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config()

    assert project_positions(rivals, NO_STOP, config, pit_loss, cliff).positions[0] == 1.0
    assert project_positions(rivals, STOP_NOW, config, pit_loss, cliff).positions[0] == 2.0


def test_a_big_enough_cushion_makes_the_same_stop_free():
    rivals = [RivalState("DISTANT", gap_s=40.0)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config()
    assert project_positions(rivals, STOP_NOW, config, pit_loss, cliff).positions[0] == 1.0


def test_stopping_at_the_same_time_as_the_car_ahead_changes_nothing():
    # Both pay the same 22 s, so the 5 s stays 5 s and the order survives. This
    # is the mandatory-stop cancellation the old model could only argue for in a
    # comment: here it simply falls out, and only when the rival really does stop.
    rivals = [RivalState("AHEAD", gap_s=-5.0, is_pitting=True, stop_loss_s=22.0)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config()
    result = project_positions(rivals, STOP_NOW, config, pit_loss, cliff)
    assert result.positions[0] == 2.0
    assert result.margins_s[0] == 0.0, "nobody behind us to keep a buffer from"


def test_staying_out_while_the_car_ahead_pits_gains_the_place():
    # The overcut mechanism, with no bonus constant anywhere: they spend 22 s in
    # the pit lane, we spend none, so a 5 s deficit becomes a 17 s lead.
    rivals = [RivalState("AHEAD", gap_s=-5.0, is_pitting=True, stop_loss_s=22.0)]
    pit_loss, cliff = _draws(22.0)
    result = project_positions(rivals, NO_STOP, _flat_config(), pit_loss, cliff)
    assert result.positions[0] == 1.0
    assert result.margins_s[0] == pytest.approx(3.0), "17 s of clear air, clipped to the cap"


def test_an_unknown_gap_keeps_a_rival_out_of_the_count():
    rivals = [RivalState("KNOWN", -1.0), RivalState("UNKNOWN", None)]
    pit_loss, cliff = _draws(0.0)
    result = project_positions(rivals, NO_STOP, _flat_config(), pit_loss, cliff)
    assert result.rivals_used == 1
    assert result.positions[0] == 2.0


# ---------------------------------------------------------------------------
# The terminal horizon — the three cases the deleted rail was patching, which
# now fall out of race-end residual netting rather than out of a one-sided
# liability. The contracts are the same; only their arithmetic moved.
# ---------------------------------------------------------------------------


def _terminal_cost(result) -> float:
    return float(result.terminal_positions[0] - result.positions[0])


def test_a_pending_stop_costs_the_cars_it_will_release_behind_us():
    rivals = [
        RivalState("SETTLED_CLOSE", gap_s=5.0, stop_pending=False),
        RivalState("SETTLED_FAR", gap_s=40.0, stop_pending=False),
    ]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=True)
    result = project_positions(rivals, NO_STOP, config, pit_loss, cliff)
    assert _terminal_cost(result) == 1.0, "only the car inside our pit loss should count"


def test_leading_a_pack_that_still_owes_its_stop_is_free():
    # #470's second case, and it now falls out by CANCELLATION rather than by
    # exemption: every car behind carries the same residual we do, so the two
    # sides net to zero and holding the lead costs nothing.
    rivals = [
        RivalState("BEHIND_1", gap_s=5.0, stop_pending=True, stop_loss_s=22.0),
        RivalState("BEHIND_2", gap_s=9.0, stop_pending=True, stop_loss_s=22.0),
    ]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=True)
    assert _terminal_cost(project_positions(rivals, NO_STOP, config, pit_loss, cliff)) == 0.0


def test_having_already_stopped_removes_the_cost_entirely():
    # #470's first case: a second set buys nothing, so staying out is free.
    rivals = [RivalState("BEHIND", gap_s=5.0, stop_pending=False)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=False)
    assert _terminal_cost(project_positions(rivals, NO_STOP, config, pit_loss, cliff)) == 0.0


def test_an_unknown_obligation_makes_no_claim():
    rivals = [RivalState("BEHIND", gap_s=5.0, stop_pending=False)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=None)
    assert _terminal_cost(project_positions(rivals, NO_STOP, config, pit_loss, cliff)) == 0.0


def test_a_rivals_unknown_obligation_makes_no_claim_either():
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=True)

    settled = [RivalState("BEHIND", gap_s=5.0, stop_pending=False)]
    unknown = [RivalState("BEHIND", gap_s=5.0, stop_pending=None, stop_loss_s=22.0)]

    assert _terminal_cost(project_positions(settled, NO_STOP, config, pit_loss, cliff)) == 1.0
    assert _terminal_cost(project_positions(unknown, NO_STOP, config, pit_loss, cliff)) == 1.0, (
        "an unknown obligation must not earn a rival a residual it may not owe"
    )


def test_a_rival_who_still_owes_a_stop_is_no_longer_free_to_pass_us():
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=False)
    # Two seconds ahead of us on track, but a whole pit stop still owed.
    pending_ahead = [RivalState("AHEAD", gap_s=-2.0, stop_pending=True, stop_loss_s=22.0)]

    result = project_positions(pending_ahead, NO_STOP, config, pit_loss, cliff)
    assert result.positions[0] == 2.0, "at the window end they are genuinely ahead"
    assert result.terminal_positions[0] == 1.0, (
        "once their own stop is served they fall behind, so the place was never really theirs"
    )


def test_an_unknown_obligation_of_OURS_suppresses_the_credit_too():
    pit_loss, cliff = _draws(22.0)
    ahead_owing = [RivalState("AHEAD", gap_s=-2.0, stop_pending=True, stop_loss_s=22.0)]

    settled = _flat_config(mandatory_stop_pending=False)
    unknown = _flat_config(mandatory_stop_pending=None)

    earned = project_positions(ahead_owing, NO_STOP, settled, pit_loss, cliff)
    assert earned.terminal_positions[0] == 1.0, (
        "we have stopped and they have not: the place is ours"
    )

    claimed = project_positions(ahead_owing, NO_STOP, unknown, pit_loss, cliff)
    assert claimed.terminal_positions[0] == claimed.positions[0], (
        "an unknown obligation of ours must make no terminal claim in either direction"
    )


def test_a_candidate_that_stops_keeps_the_credit_even_when_our_obligation_is_unknown():
    pit_loss, cliff = _draws(22.0)
    behind_owing = [RivalState("BEHIND", gap_s=5.0, stop_pending=True, stop_loss_s=22.0)]
    unknown = _flat_config(mandatory_stop_pending=None)

    result = project_positions(behind_owing, STOP_NOW, unknown, pit_loss, cliff)
    assert result.positions[0] == 2.0, "our stop lets them past inside the window"
    assert result.terminal_positions[0] == 1.0, (
        "they only passed us because they had not stopped; once they do, the place comes back"
    )


def test_a_likely_future_neutralisation_shrinks_the_cost():
    # The option value: if a Safety Car is likely to cover the stop later, the
    # deferred cost is smaller, so fewer cars fit inside the exposure window.
    rivals = [RivalState("BEHIND", gap_s=16.0, stop_pending=False)]
    pit_loss, cliff = _draws(22.0)

    without_option = _flat_config(mandatory_stop_pending=True, future_neutralisation_prob=0.0)
    with_option = _flat_config(
        mandatory_stop_pending=True,
        future_neutralisation_prob=0.9,
        neutralisation_saving_s=8.0,
    )
    assert (
        _terminal_cost(project_positions(rivals, NO_STOP, without_option, pit_loss, cliff)) == 1.0
    )
    assert _terminal_cost(project_positions(rivals, NO_STOP, with_option, pit_loss, cliff)) == 0.0


def test_a_candidate_that_stops_carries_no_deferred_cost():
    rivals = [RivalState("BEHIND", gap_s=5.0, stop_pending=False)]
    pit_loss, cliff = _draws(22.0)
    config = _flat_config(mandatory_stop_pending=True)
    assert _terminal_cost(project_positions(rivals, STOP_NOW, config, pit_loss, cliff)) == 0.0


def test_the_future_neutralisation_probability_stays_a_probability():
    assert future_neutralisation_probability(0.0179, 0) == 0.0
    assert 0.0 < future_neutralisation_probability(0.0179, 20) < 1.0
    # The naive rate * laps form would return 8.95 here.
    assert future_neutralisation_probability(0.0179, 500) <= 1.0


# ---------------------------------------------------------------------------
# Eligibility — a candidate with no target must not be scored (#434)
# ---------------------------------------------------------------------------


def test_only_live_rivals_inside_the_measured_band_are_undercut_targets():
    config = ProjectionConfig(undercut_band_s=4.91)
    rivals = [
        RivalState("CLOSE_AHEAD", gap_s=-1.8),
        RivalState("FAR_AHEAD", gap_s=-12.0),
        RivalState("BEHIND", gap_s=2.0),
    ]
    assert undercut_targets(rivals, config) == ["CLOSE_AHEAD"]


def test_no_reachable_rival_means_no_undercut_target_at_all():
    config = ProjectionConfig(undercut_band_s=4.91)
    rivals = [RivalState("FAR_AHEAD", gap_s=-30.0), RivalState("BEHIND", gap_s=5.0)]
    assert undercut_targets(rivals, config) == []


def test_a_car_already_in_the_pit_lane_cannot_be_undercut():
    config = ProjectionConfig(undercut_band_s=4.91)
    rivals = [
        RivalState("SERVING_A_STOP", gap_s=-2.0, is_pitting=True),
        RivalState("RACING", gap_s=-3.0, is_pitting=False),
    ]
    assert undercut_targets(rivals, config) == ["RACING"]


def test_an_overcut_needs_a_car_ahead_actually_in_the_pit_lane():
    rivals = [
        RivalState("AHEAD_PITTING", gap_s=-3.0, is_pitting=True),
        RivalState("AHEAD_STAYING", gap_s=-6.0, is_pitting=False),
        RivalState("BEHIND_PITTING", gap_s=4.0, is_pitting=True),
    ]
    assert overcut_targets(rivals) == ["AHEAD_PITTING"]


# ---------------------------------------------------------------------------
# Far-field targets (#439)
# ---------------------------------------------------------------------------


def test_the_leader_who_pits_early_ranks_closer_than_the_screen_suggests():
    # Víctor's case: we run second, the leader stops and drops behind a train of
    # cars. On the timing screen he is now far away, but once we take our own
    # stop he is the car we come out racing.
    config = ProjectionConfig(racing_laps=5.0)
    rivals = [
        RivalState("LEADER", gap_s=-1.5, is_pitting=True, stop_loss_s=22.0, stop_pending=True),
        RivalState("MIDFIELD", gap_s=18.0, stop_pending=True, stop_loss_s=22.0),
    ]
    ranked = rank_targets(rivals, config, our_pit_loss_s=22.0)
    assert ranked[0].driver == "LEADER"
    leader = next(target for target in ranked if target.driver == "LEADER")
    assert leader.projected_gap_s == pytest.approx(-1.5, abs=0.01), (
        "both cars pay the same pit loss, so the gap survives the cycle intact"
    )


def test_a_rival_who_has_already_stopped_gains_on_us_across_the_cycle():
    config = ProjectionConfig(racing_laps=5.0)
    rivals = [RivalState("DONE_STOPPING", gap_s=-10.0, stop_pending=False)]
    ranked = rank_targets(rivals, config, our_pit_loss_s=22.0)
    assert ranked[0].projected_gap_s < -10.0, (
        "they owe nothing and we owe 22 s, so they are further ahead after the cycle"
    )


def test_ranking_ignores_rivals_whose_gap_is_unknown():
    config = ProjectionConfig(racing_laps=5.0)
    rivals = [RivalState("KNOWN", gap_s=-4.0), RivalState("UNKNOWN", gap_s=None)]
    assert [target.driver for target in rank_targets(rivals, config, 22.0)] == ["KNOWN"]


def test_an_unsettled_obligation_is_not_charged_a_pit_stop():
    # stop_pending=None means the compound history could not settle it. Treating
    # that as "will stop" would invent twenty-odd seconds of someone else's race
    # and pull them artificially toward us in the ranking.
    config = ProjectionConfig(racing_laps=5.0)
    unknown = [RivalState("UNKNOWN", gap_s=-10.0, stop_pending=None, stop_loss_s=22.0)]
    known = [RivalState("KNOWN", gap_s=-10.0, stop_pending=True, stop_loss_s=22.0)]
    assert rank_targets(unknown, config, 22.0)[0].projected_gap_s == pytest.approx(-32.0, abs=0.01)
    assert rank_targets(known, config, 22.0)[0].projected_gap_s == pytest.approx(-10.0, abs=0.01)


# ---------------------------------------------------------------------------
# Racing scenarios — the situations the redesign exists to get right
# ---------------------------------------------------------------------------


def test_the_race_ending_behind_the_safety_car_makes_a_stop_pointless():
    # Art. 55.17: if the Safety Car is still out on the last lap the race
    # finishes behind it. With no racing laps left, fresh tyres have nothing to
    # buy and the pit loss is pure surrender — the Qatar case, emerging from the
    # arithmetic instead of from a rail that forced PIT_NOW.
    rivals = [RivalState("BEHIND_1", gap_s=1.5), RivalState("BEHIND_2", gap_s=3.0)]
    endgame = _flat_config(racing_laps=0.0)
    pit_loss, cliff = _draws(22.0)

    stay = project_positions(rivals, NO_STOP, endgame, pit_loss, cliff)
    box = project_positions(rivals, STOP_NOW, endgame, pit_loss, cliff)
    assert stay.positions[0] == 1.0
    assert box.positions[0] == 3.0, "queue positions are surrendered and cannot be raced back"
    assert payoff(stay, 1, endgame)[0] > payoff(box, 1, endgame)[0]


def test_double_stacking_the_second_car_costs_it_the_extra_wait():
    # Team-mates stopping on the same lap: the second car waits for the first to
    # be released, so it carries a longer stop. The projection needs no special
    # case, only the right number in stop_loss_s.
    rivals = [RivalState("RIVAL", gap_s=-4.0, is_pitting=True, stop_loss_s=22.0)]
    config = _flat_config()
    cliff = np.full(1, 99.0)

    first_car = project_positions(rivals, STOP_NOW, config, np.full(1, 22.0), cliff)
    second_car = project_positions(rivals, STOP_NOW, config, np.full(1, 25.0), cliff)
    assert first_car.positions[0] == 2.0
    assert second_car.positions[0] == 2.0
    assert second_car.margins_s[0] <= first_car.margins_s[0]


def test_the_undercut_band_covers_the_drs_range_and_stops_well_short_of_a_pit_cycle():
    # Sanity on the measured band: a car inside the DRS window (one second) is
    # always a live undercut target, and one a full pit cycle away never is.
    config = ProjectionConfig()
    assert undercut_targets([RivalState("DRS_RANGE", gap_s=-0.9)], config) == ["DRS_RANGE"]
    assert undercut_targets([RivalState("A_PIT_CYCLE_AWAY", gap_s=-22.0)], config) == []


# ---------------------------------------------------------------------------
# Payoff
# ---------------------------------------------------------------------------


def test_varying_draws_reach_the_payoff_when_a_rival_sits_inside_the_pit_loss():
    config = _flat_config(mandatory_stop_pending=False)
    # 23.2 s sits inside the 22.0-24.4 s support: some draws clear this car, some
    # do not, which is precisely the condition the assertion needs.
    rivals = [RivalState("INSIDE_THE_SUPPORT", gap_s=23.2, stop_pending=False)]
    pit_loss, cliff = _sampled_draws(pit_loss=(22.0, 23.2, 24.4), cliff=(1.5, 3.0, 4.5))

    payoffs = payoff(project_positions(rivals, STOP_NOW, config, pit_loss, cliff), 2, config)

    assert len(set(payoffs.tolist())) > 1, (
        "identical payoffs across varying draws means the sampling is not reaching the score"
    )
    assert np.percentile(payoffs, 90) > np.percentile(payoffs, 10)


def test_the_margin_can_break_a_tie_but_never_outvote_a_position():
    config = _flat_config()
    tight = [RivalState("BEHIND", gap_s=0.2)]
    clear = [RivalState("BEHIND", gap_s=3.0)]
    pit_loss, cliff = _draws(0.0)

    tight_payoff = payoff(project_positions(tight, NO_STOP, config, pit_loss, cliff), 1, config)
    clear_payoff = payoff(project_positions(clear, NO_STOP, config, pit_loss, cliff), 1, config)
    assert clear_payoff[0] > tight_payoff[0]
    assert clear_payoff[0] - tight_payoff[0] < 1.0, "a margin must never be worth a whole position"


def test_the_projection_is_deterministic():
    rivals = [RivalState("A", -2.0), RivalState("B", 6.0)]
    pit_loss, cliff = _draws(22.0, n=50)
    config = _flat_config()
    first = project_positions(rivals, STOP_NOW, config, pit_loss, cliff)
    second = project_positions(rivals, STOP_NOW, config, pit_loss, cliff)
    assert np.array_equal(first.positions, second.positions)
    assert len(set(first.positions.tolist())) == 1, "identical draws must give identical outcomes"


# ---------------------------------------------------------------------------
# Ground truth — the gate for the engine PR
# ---------------------------------------------------------------------------


@_skip_no_raw
def test_the_projection_reproduces_real_pit_stop_rejoins():
    truth = measure_projection_ground_truth()

    assert truth.sample_size >= MIN_GROUND_TRUTH_SAMPLE, (
        f"only {truth.sample_size} usable green-flag stops; the ground truth needs "
        f"{MIN_GROUND_TRUTH_SAMPLE} to mean anything"
    )
    assert truth.within_one >= MIN_WITHIN_ONE, (
        f"the projection lands within one position on only {truth.within_one:.1%} of "
        f"{truth.sample_size} real green-flag pit stops (floor {MIN_WITHIN_ONE:.0%}). "
        "A sign flip or a dropped rival looks exactly like this."
    )


# ---------------------------------------------------------------------------
# NaN is not a number the projection may use (final-audit F3-4)
# ---------------------------------------------------------------------------


def test_a_nan_gap_is_treated_as_unknown_not_as_zero():
    rivals = [RivalState("KNOWN", -1.0), RivalState("NAN", float("nan"))]
    pit_loss, cliff = _draws(22.0)
    result = project_positions(rivals, STOP_NOW, _flat_config(), pit_loss, cliff)
    assert result.rivals_used == 1
    assert np.isfinite(result.positions).all()
    assert np.isfinite(result.margins_s).all()


def test_a_nan_gap_never_counts_as_ahead():
    assert not RivalState("NAN", float("nan")).is_ahead
    assert not RivalState("INF", float("inf")).is_ahead
    assert RivalState("NAN", float("nan")).gap_ahead_s is None


# ---------------------------------------------------------------------------
# The two reasons a strategist delays a stop
# ---------------------------------------------------------------------------

STOP_NEXT_LAP = DriverPlan("OVERCUT", stops_in_window=True, stop_offset_laps=1)


def _delta(plan: DriverPlan, config: ProjectionConfig, neutralised=False) -> float:
    """Seconds this plan loses over the window, for a single deterministic draw."""
    pit_loss, cliff = _draws(22.0)
    return float(driver_time_delta(plan, pit_loss, cliff, config, neutralised)[0])


def test_running_on_in_clean_air_is_worth_exactly_the_measured_gain():
    """One lap held back buys one lap of the circuit's clean-air gain, no more."""
    config = _flat_config(clean_air_gain_s=0.6)
    assert _delta(STOP_NOW, config) - _delta(STOP_NEXT_LAP, config) == pytest.approx(0.6)


def test_waiting_a_lap_is_paid_only_when_the_safety_car_has_not_already_come():
    config = _flat_config(neutralisation_saving_s=8.0, neutralisation_onset_rate=0.075)

    racing = _delta(STOP_NOW, config) - _delta(STOP_NEXT_LAP, config)
    assert racing == pytest.approx(0.075 * 8.0)

    already_out = _delta(STOP_NOW, config, neutralised=True) - _delta(
        STOP_NEXT_LAP, config, neutralised=True
    )
    assert already_out == pytest.approx(0.0)


def test_a_circuit_that_never_throws_a_safety_car_pays_nothing_for_waiting():
    """The term has to vanish where the hazard does, or it becomes a free bonus."""
    config = _flat_config(neutralisation_saving_s=8.0, neutralisation_onset_rate=0.0)
    assert _delta(STOP_NOW, config) == pytest.approx(_delta(STOP_NEXT_LAP, config))


# ---------------------------------------------------------------------------
# The rejoin readout — the PIT EXIT card's number, and the config it must be
# computed at for its published accuracy to describe it
# ---------------------------------------------------------------------------


def test_the_card_and_the_graded_harness_read_the_same_config():
    from src.agents.position_projection import REJOIN_CLIFF_LAPS, REJOIN_CONFIG, REJOIN_PLAN
    from src.strategy.eval import projection as harness

    assert harness._GROUND_TRUTH_CONFIG is REJOIN_CONFIG, (
        "the harness declared its own config again; the card's accuracy label "
        "now describes a different estimator"
    )
    assert harness._STOP_NOW is REJOIN_PLAN
    assert harness._GROUND_TRUTH_CLIFF_LAPS == REJOIN_CLIFF_LAPS


def test_the_rejoin_is_read_at_two_laps_not_at_the_runtime_five():
    from src.agents.position_projection import project_rejoin

    rivals = [
        RivalState(driver="AAA", gap_s=-30.0),
        # Slower than us by half a second a lap: over two racing laps they are
        # still inside our pit loss, over five they have dropped out of it.
        RivalState(driver="BBB", gap_s=19.0, pace_delta_s=0.5),
    ]
    pit_loss = np.full(200, 21.0)

    readout = project_rejoin(rivals, pit_loss, current_position=2)
    assert readout is not None

    five_lap = project_positions(
        rivals, STOP_NOW, _flat_config(window_laps=5, racing_laps=5.0), pit_loss, np.full(200, 99.0)
    )
    assert readout.slot != int(five_lap.positions[0]), (
        "the fixture no longer separates the horizons; it cannot see the mutation"
    )
    assert readout.slot == 3, f"two-lap rejoin puts us behind both cars: {readout}"


def test_the_readout_names_the_cars_from_one_coherent_draw():
    from src.agents.position_projection import project_rejoin

    rivals = [
        RivalState(driver="AAA", gap_s=-8.0),
        RivalState(driver="BBB", gap_s=-1.0),
        RivalState(driver="CCC", gap_s=12.0),
        RivalState(driver="DDD", gap_s=40.0),
    ]

    readout = project_rejoin(rivals, np.full(500, 22.0), current_position=3)

    assert readout is not None
    assert readout.slot == 4, f"three cars project ahead of us: {readout}"
    assert readout.ahead is not None and readout.ahead.driver == "CCC", (
        f"the nearest of the three ahead is CCC at -10 s: {readout.ahead}"
    )
    assert readout.behind is not None and readout.behind.driver == "DDD", (
        f"the only car left behind is DDD at +18 s: {readout.behind}"
    )
    assert readout.ahead.gap_s == pytest.approx(-10.0)
    assert readout.behind.gap_s == pytest.approx(18.0)
    assert readout.band == 0, "identical draws cannot disagree about the slot"
    assert readout.from_position == 3


def test_no_cliff_value_can_move_the_rejoin():
    from src.agents.position_projection import REJOIN_CONFIG, REJOIN_PLAN, project_rejoin

    assert REJOIN_CONFIG.cliff_loss_s == 0.0, (
        "the rejoin prices the geometry of the stop, not the tyre it is on; a "
        "nonzero cliff loss here makes 'if we box now' tyre-model-dependent"
    )
    assert REJOIN_PLAN.stop_offset_laps == 0, (
        "a stop taken later runs laps on the old set, and then the cliff is "
        "not a modelling choice but a real cost"
    )

    rivals = [RivalState(driver="AAA", gap_s=-5.0), RivalState(driver="BBB", gap_s=6.0)]
    pit_loss = np.full(64, 21.0)
    baseline = project_rejoin(rivals, pit_loss, current_position=2)

    # `project_rejoin` fixes its own cliff, so the invariance is asserted where a
    # caller could still change it: the delta the readout is built on.
    far = driver_time_delta(REJOIN_PLAN, pit_loss, np.full(64, 99.0), REJOIN_CONFIG, False)
    for value in (0.25, 0.0, -3.0):
        other = driver_time_delta(REJOIN_PLAN, pit_loss, np.full(64, value), REJOIN_CONFIG, False)
        assert np.array_equal(far, other), f"a cliff of {value} moved the stop's cost"
    # Both rivals project ahead: a 21 s stop drops us past a car 5 s up the
    # road and past one 6 s behind, so the slot is third of three.
    assert baseline is not None and baseline.slot == 3


def test_no_traffic_means_no_readout_rather_than_a_position():
    from src.agents.position_projection import project_rejoin

    pit_loss = np.full(16, 21.0)
    assert project_rejoin([], pit_loss, current_position=1) is None
    assert project_rejoin([RivalState(driver="AAA", gap_s=None)], pit_loss, 1) is None
    assert project_rejoin([RivalState(driver="AAA", gap_s=float("nan"))], pit_loss, 1) is None


def test_an_unknown_current_position_stays_unknown():
    from src.agents.position_projection import project_rejoin

    rivals = [RivalState(driver="AAA", gap_s=-5.0), RivalState(driver="BBB", gap_s=6.0)]
    readout = project_rejoin(rivals, np.full(16, 21.0), current_position=None)
    assert readout is not None
    assert readout.from_position is None
