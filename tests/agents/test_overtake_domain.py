"""Keep out-of-domain overtakes unknown and restrict rolling features to labelled battles."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent.parent
_PAIRS = ROOT / "data" / "processed" / "overtake_labeled" / "overtake_pairs_2023_2025.parquet"
_FEATURED = ROOT / "data" / "processed" / "laps_featured_2025.parquet"
_HAS_MODELS = (ROOT / "data" / "models" / "tire_degradation" / "routing_config.json").exists()

# Importing the module builds RaceSituationConfig, which reads data/models/.
pytestmark = pytest.mark.skipif(
    not _HAS_MODELS, reason="importing race_situation_agent reads data/models/ (HF, not git)"
)


# --- the domain itself, re-derived from the labelled artefact -----------------


@pytest.mark.data
@pytest.mark.skipif(not _PAIRS.exists(), reason="labelled overtake pairs absent")
def test_the_declared_domain_is_the_one_the_labelled_pairs_span():
    """The constant is a claim about the training set; this checks it against the set."""
    from src.agents.race_situation_agent import _TRAINED_MAX_GAP_S

    gaps = pd.read_parquet(_PAIRS, columns=["gap_ahead_s"])["gap_ahead_s"]
    assert gaps.max() == pytest.approx(_TRAINED_MAX_GAP_S, abs=1e-6), (
        f"the labelled pairs reach {gaps.max()}, the declared domain is {_TRAINED_MAX_GAP_S}"
    )
    assert (gaps > _TRAINED_MAX_GAP_S).sum() == 0


@pytest.mark.data
@pytest.mark.skipif(not _PAIRS.exists(), reason="labelled overtake pairs absent")
def test_the_unknown_circuit_code_is_not_a_trained_cluster():
    """0 was the old default and it is a REAL cluster; the sentinel must not be one."""
    from src.agents.race_situation_agent import _UNKNOWN_CIRCUIT_CLUSTER

    trained = set(pd.read_parquet(_PAIRS, columns=["circuit_cluster"])["circuit_cluster"].unique())
    assert _UNKNOWN_CIRCUIT_CLUSTER not in trained, (
        f"the unknown code {_UNKNOWN_CIRCUIT_CLUSTER} collides with a trained cluster"
    )


@pytest.mark.data
@pytest.mark.skipif(not _FEATURED.exists(), reason="featured parquet absent")
def test_the_gate_is_not_vacuous_on_real_races():
    """A gate that never fires proves nothing. This pins that it fires on four laps in ten."""
    from src.agents.race_situation_agent import _TRAINED_MAX_GAP_S
    from src.f1_strat_manager.laps_augment import augment_featured_laps

    laps = augment_featured_laps(pd.read_parquet(_FEATURED), 2025)
    laps = laps[laps["Year"] == 2025].copy()
    if "Time_s" not in laps.columns:
        laps["Time_s"] = pd.to_timedelta(laps["Time"]).dt.total_seconds()

    gaps: list[float] = []
    for _gp, race in laps.groupby("GP_Name"):
        for _lap, grp in race.groupby("LapNumber"):
            usable = grp.dropna(subset=["Position", "LapTime_s", "Time_s"])
            usable = usable[usable["Position"] > 0]
            by_pos = dict(zip(usable["Position"], usable["Time_s"]))
            for pos, t_x in by_pos.items():
                t_y = by_pos.get(pos - 1)
                if t_y is not None:
                    gaps.append(abs(t_x - t_y))

    assert gaps, "no adjacent pairs found: this would hold vacuously"
    outside = sum(1 for g in gaps if g > _TRAINED_MAX_GAP_S)
    share = outside / len(gaps)
    assert 0.30 < share < 0.55, (
        f"{share:.1%} of adjacent pairs are out of domain; the fix was measured at 43.1% "
        "and a large move means the pairing rule or the artefact changed"
    )


# --- the parser: unknown must not become 0.0 ----------------------------------


def test_an_out_of_domain_answer_parses_as_unknown_not_as_zero():
    """The whole point. 0.0 is what the regulation asserts under a Safety Car."""
    from src.agents.race_situation_agent import _parse_tool_outputs

    class _Msg:
        content = (
            "P(overtake) = UNKNOWN (gap 9.11s is beyond N11's trained 2.5s domain; "
            "no labelled example exists out here) | gap=9.11s | "
            "pace_delta=0.400s/lap | DRS: inactive"
        )

    parsed = _parse_tool_outputs([_Msg()])
    assert parsed["overtake_prob"] is None
    # The other two are measurements, not model output, so they survive the decline.
    assert parsed["gap_ahead_s"] == pytest.approx(9.11)
    assert parsed["pace_delta_s"] == pytest.approx(0.400)


def test_an_in_domain_answer_still_parses_to_its_number():
    from src.agents.race_situation_agent import _parse_tool_outputs

    class _Msg:
        content = "P(overtake) = 0.412 | gap=1.20s | pace_delta=-0.300s/lap | DRS: active"

    parsed = _parse_tool_outputs([_Msg()])
    assert parsed["overtake_prob"] == pytest.approx(0.412)


def test_a_tool_that_never_ran_leaves_the_probability_unknown():
    """Previously this defaulted to 0.0, which reads as "no chance" rather than "no answer"."""
    from src.agents.race_situation_agent import _parse_tool_outputs

    assert _parse_tool_outputs([])["overtake_prob"] is None


def test_a_declined_call_does_not_let_a_later_pair_fill_its_probability():
    """Keep the first battle's unknown probability, gap and pace together."""
    from src.agents.race_situation_agent import _parse_tool_outputs

    class _Declined:
        content = (
            "P(overtake) = UNKNOWN (gap 9.11s is beyond N11's trained 2.5s domain) | "
            "gap=9.11s | pace_delta=0.400s/lap | DRS: inactive"
        )

    class _OtherPair:
        content = "P(overtake) = 0.512 | gap=0.80s | pace_delta=-0.900s/lap | DRS: active"

    parsed = _parse_tool_outputs([_Declined(), _OtherPair()])

    assert parsed["overtake_prob"] is None, "the second pair's probability filled the hole"
    assert parsed["gap_ahead_s"] == pytest.approx(9.11)
    assert parsed["pace_delta_s"] == pytest.approx(0.400)


# --- the consumers ------------------------------------------------------------


def test_an_unknown_probability_cannot_raise_the_threat_level():
    """It is not evidence, so it must not band as if it were. And it must not crash."""
    from src.agents.race_situation_agent import RaceSituationOutput

    unknown = RaceSituationOutput(overtake_prob=None, sc_prob_3lap=0.0)
    assert unknown.threat_level == "LOW"


def test_an_unknown_probability_does_not_suppress_the_other_signals():
    """The SC terms and the live-neutralisation flag are evaluated exactly as before."""
    from src.agents.race_situation_agent import CFG, RaceSituationOutput

    neutralised = RaceSituationOutput(
        overtake_prob=None, sc_prob_3lap=0.0, sc_currently_active=True
    )
    assert neutralised.threat_level == "HIGH"
    measured = RaceSituationOutput(overtake_prob=0.1, sc_prob_3lap=0.05, sc_currently_active=True)
    assert measured.threat_level == "HIGH"

    sc_says_so = RaceSituationOutput(overtake_prob=None, sc_prob_3lap=CFG.high_sc)
    assert sc_says_so.threat_level == "HIGH"

    medium = RaceSituationOutput(overtake_prob=None, sc_prob_3lap=CFG.medium_sc)
    assert medium.threat_level == "MEDIUM"


def test_a_known_probability_bands_exactly_as_it_did():
    """The in-domain path must be untouched by all of this."""
    from src.agents.race_situation_agent import CFG, RaceSituationOutput

    assert (
        RaceSituationOutput(overtake_prob=CFG.high_overtake, sc_prob_3lap=0.0).threat_level
        == "HIGH"
    )
    assert (
        RaceSituationOutput(overtake_prob=CFG.medium_overtake, sc_prob_3lap=0.0).threat_level
        == "MEDIUM"
    )
    assert RaceSituationOutput(overtake_prob=0.0, sc_prob_3lap=0.0).threat_level == "LOW"


def test_the_prose_renderer_never_formats_none_as_a_number():
    """`f"{None:.2f}"` raises, and this value is rendered into the RCM override note."""
    from src.agents.race_situation_agent import _OUT_OF_DOMAIN_MARKER, _fmt_prob

    assert _fmt_prob(None) == _OUT_OF_DOMAIN_MARKER
    assert _fmt_prob(0.4123) == "0.41"


def test_the_dashboard_shows_an_absence_rather_than_zero_percent():
    """ "overtake 0%" and "we cannot say" would prompt opposite calls on the pit wall."""
    from src.pitwall.agent_formatters import format_situation

    _headline, _colour, body, _status = format_situation(
        {"overtake_prob": None, "sc_prob_3lap": 0.1, "threat_level": "LOW"}
    )
    overtake_line = next(text for text, _c in body if text.startswith("overtake"))
    assert "0%" not in overtake_line
    assert "—" in overtake_line


# --- the rolling window -------------------------------------------------------


def _battle_lap(
    driver: str, lap: int, lap_time_s: float, elapsed_s: float, position: float
) -> dict:
    return {
        "Driver": driver,
        "LapNumber": lap,
        "LapTime": pd.Timedelta(seconds=lap_time_s),
        "Time": pd.Timedelta(seconds=elapsed_s),
        "Position": position,
    }


def test_the_rolling_window_pairs_by_lap_number_not_by_array_position():
    """The first sibling defect: one car missing a lap shifted every subtraction."""
    from src.agents.race_situation_agent import _pair_rolling_features

    laps_recent = pd.DataFrame(
        [
            _battle_lap("X", 8, 91.0, 800.0, 5.0),
            _battle_lap("X", 9, 92.0, 892.0, 5.0),
            _battle_lap("X", 10, 90.0, 982.0, 5.0),
            _battle_lap("Y", 8, 90.0, 799.0, 4.0),
            _battle_lap("Y", 10, 89.0, 981.0, 4.0),
        ]
    )

    rolling, trend = _pair_rolling_features(
        laps_recent,
        driver_x="X",
        driver_y="Y",
        lap_number=10,
        gap_ahead_s=1.0,
        pace_delta_s=1.0,
    )

    # Battle laps 8 and 10: deltas +1.0 and +1.0 -> mean 1.0.
    assert rolling == pytest.approx(1.0)
    # gap_trend over the battle series: (982-981) - (800-799) = 0.0.
    assert trend == pytest.approx(0.0)


def test_a_lap_the_pair_spent_outside_the_domain_is_not_in_the_series():
    """Exclude earlier laps where the cars exceeded the trained gap."""
    from src.agents.race_situation_agent import _pair_rolling_features

    laps_recent = pd.DataFrame(
        [
            _battle_lap("X", 8, 91.0, 804.0, 5.0),
            _battle_lap("X", 9, 92.0, 895.0, 5.0),
            _battle_lap("X", 10, 90.0, 983.0, 5.0),
            _battle_lap("Y", 8, 90.0, 800.0, 4.0),
            _battle_lap("Y", 9, 89.0, 892.0, 4.0),
            _battle_lap("Y", 10, 88.0, 981.0, 4.0),
        ]
    )

    rolling, trend = _pair_rolling_features(
        laps_recent,
        driver_x="X",
        driver_y="Y",
        lap_number=10,
        gap_ahead_s=2.0,
        pace_delta_s=2.0,
    )

    assert rolling == pytest.approx(2.0), "a lap outside the trained gap entered the series"
    assert trend == 0.0, "a non-battle lap was used as the previous gap"


def test_a_lap_where_the_cars_had_swapped_order_is_not_in_the_series():
    """Exclude laps where the chaser was ahead."""
    from src.agents.race_situation_agent import _pair_rolling_features

    laps_recent = pd.DataFrame(
        [
            # Lap 9: X is AHEAD of Y, so for the (X chasing Y) pair this lap does not exist.
            _battle_lap("X", 9, 92.0, 890.0, 4.0),
            _battle_lap("Y", 9, 89.0, 891.0, 5.0),
            _battle_lap("X", 10, 90.0, 982.0, 5.0),
            _battle_lap("Y", 10, 88.0, 981.0, 4.0),
        ]
    )

    rolling, trend = _pair_rolling_features(
        laps_recent,
        driver_x="X",
        driver_y="Y",
        lap_number=10,
        gap_ahead_s=1.0,
        pace_delta_s=2.0,
    )

    assert rolling == pytest.approx(2.0)
    assert trend == 0.0


def test_without_a_position_column_no_history_is_invented():
    """The membership rule needs Position; absent it, N12's first-row semantics is honest."""
    from src.agents.race_situation_agent import _pair_rolling_features

    no_position = pd.DataFrame(
        [
            {
                "Driver": driver,
                "LapNumber": 9,
                "LapTime": pd.Timedelta(seconds=lap_time),
                "Time": pd.Timedelta(seconds=elapsed),
            }
            for driver, lap_time, elapsed in (("X", 91.0, 891.0), ("Y", 90.0, 890.0))
        ]
    )

    rolling, trend = _pair_rolling_features(
        no_position,
        driver_x="X",
        driver_y="Y",
        lap_number=10,
        gap_ahead_s=1.0,
        pace_delta_s=0.75,
    )
    assert rolling == pytest.approx(0.75)
    assert trend == 0.0


def test_a_pair_with_no_shared_history_falls_back_to_this_lap():
    """`min_periods=1` in N12: the first lap of a pair's series still yields a value."""
    from src.agents.race_situation_agent import _pair_rolling_features

    empty = pd.DataFrame(columns=["Driver", "LapNumber", "LapTime", "Time", "Position"])
    rolling, trend = _pair_rolling_features(
        empty, driver_x="X", driver_y="Y", lap_number=5, gap_ahead_s=1.0, pace_delta_s=0.25
    )
    assert rolling == pytest.approx(0.25)
    assert trend == 0.0
