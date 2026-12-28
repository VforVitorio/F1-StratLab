"""Reconstruct the previous eligible lap within the driver's current stint."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.simulation.race_state_manager import RaceStateManager

ROOT = Path(__file__).parent.parent.parent
RACE_DIR = ROOT / "data" / "raw" / "2025" / "Monaco"

OUR_DRIVER = "NOR"


def _raw_frame(laps: list[dict]) -> pd.DataFrame:
    rows = []
    for lap in laps:
        rows.append(
            {
                "Driver": OUR_DRIVER,
                "Team": "McLaren",
                "LapNumber": float(lap["lap"]),
                "LapTime": pd.to_timedelta(lap["seconds"], unit="s"),
                "Time": pd.to_timedelta(lap["lap"] * 90.0, unit="s"),
                "Position": 1.0,
                "Compound": "MEDIUM",
                "TyreLife": float(lap.get("tyre_life", lap["lap"])),
                "TrackStatus": lap.get("status", "1"),
                "Stint": float(lap.get("stint", 1)),
                "IsAccurate": lap.get("accurate", True),
                "Deleted": lap.get("deleted", False),
            }
        )
    return pd.DataFrame(rows)


def _manager(frame: pd.DataFrame) -> RaceStateManager:
    return RaceStateManager(
        frame, driver_code=OUR_DRIVER, team="McLaren", gp_name="Monaco", year=2025
    )


# ---------------------------------------------------------------------------
# The reconstruction
# ---------------------------------------------------------------------------


def test_a_raw_frame_gets_the_previous_lap_instead_of_nothing():
    """The whole point: no Prev_LapTime column, and the value still arrives."""
    rsm = _manager(
        _raw_frame(
            [
                {"lap": 1, "seconds": 80.0},
                {"lap": 2, "seconds": 76.0},
                {"lap": 3, "seconds": 75.5},
                {"lap": 4, "seconds": 75.2},
            ]
        )
    )

    assert rsm.get_driver_state(3)["prev_lap_time"] == pytest.approx(76.0)
    assert rsm.get_driver_state(4)["prev_lap_time"] == pytest.approx(75.5)


def test_lap_one_and_the_lap_after_it_stay_unknown():
    rsm = _manager(
        _raw_frame(
            [
                {"lap": 1, "seconds": 80.0},
                {"lap": 2, "seconds": 76.0},
                {"lap": 3, "seconds": 75.5},
            ]
        )
    )

    assert rsm.get_driver_state(1)["prev_lap_time"] is None
    assert rsm.get_driver_state(2)["prev_lap_time"] is None


def test_an_out_lap_never_becomes_the_anchor():
    rsm = _manager(
        _raw_frame(
            [
                {"lap": 9, "seconds": 75.5, "stint": 1, "tyre_life": 9},
                {"lap": 10, "seconds": 95.0, "stint": 1, "tyre_life": 10, "accurate": False},
                {"lap": 11, "seconds": 97.6, "stint": 2, "tyre_life": 1, "accurate": False},
                {"lap": 12, "seconds": 75.3, "stint": 2, "tyre_life": 2},
                {"lap": 13, "seconds": 75.1, "stint": 2, "tyre_life": 3},
            ]
        )
    )

    assert rsm.get_driver_state(12)["prev_lap_time"] is None, (
        "anchored on the out-lap: 22 s wrong, worse than the 90.0 it replaces"
    )
    assert rsm.get_driver_state(13)["prev_lap_time"] == pytest.approx(75.3)


def test_the_shift_does_not_cross_a_stint_boundary():
    rsm = _manager(
        _raw_frame(
            [
                {"lap": 5, "seconds": 75.5, "stint": 1, "tyre_life": 5},
                {"lap": 6, "seconds": 75.4, "stint": 1, "tyre_life": 6},
                {"lap": 7, "seconds": 75.0, "stint": 2, "tyre_life": 1},
                {"lap": 8, "seconds": 74.8, "stint": 2, "tyre_life": 2},
            ]
        )
    )

    assert rsm.get_driver_state(7)["prev_lap_time"] is None
    assert rsm.get_driver_state(8)["prev_lap_time"] == pytest.approx(75.0)


def test_a_deleted_lap_is_skipped_and_the_shift_reaches_past_it():
    rsm = _manager(
        _raw_frame(
            [
                {"lap": 6, "seconds": 75.5},
                {"lap": 7, "seconds": 75.4, "deleted": True},
                {"lap": 8, "seconds": 75.2},
            ]
        )
    )

    assert rsm.get_driver_state(8)["prev_lap_time"] == pytest.approx(75.5)


def test_the_featured_column_wins_when_it_carries_a_value():
    """Featured-parquet callers must be untouched: their own column takes precedence."""
    frame = _raw_frame(
        [
            {"lap": 6, "seconds": 75.5},
            {"lap": 7, "seconds": 75.4},
            {"lap": 8, "seconds": 75.2},
        ]
    )
    frame["Prev_LapTime"] = [float("nan"), 61.0, 62.0]

    rsm = _manager(frame)

    assert rsm.get_driver_state(8)["prev_lap_time"] == pytest.approx(62.0)
    # A NaN in the column is not a value, so lap 6 falls through to the
    # reconstruction rather than being trusted. `Series.get` returns the stored NaN
    # rather than a default, which is the trap this branch exists to avoid.
    assert rsm.get_driver_state(6)["prev_lap_time"] is None


def test_a_frame_without_stint_yields_no_reconstruction_rather_than_a_wrong_one():
    frame = _raw_frame([{"lap": 6, "seconds": 75.5}, {"lap": 7, "seconds": 75.4}])
    frame = frame.drop(columns=["Stint"])

    rsm = _manager(frame)

    assert rsm.get_driver_state(7)["prev_lap_time"] is None


# ---------------------------------------------------------------------------
# The real raw schema — a synthetic frame cannot prove the column names match
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not (RACE_DIR / "laps.parquet").exists(),
    reason="needs data/raw/2025/Monaco/ (HF, not git)",
)
def test_the_real_monaco_parquet_gets_a_plausible_anchor_on_most_laps():
    raw = pd.read_parquet(RACE_DIR / "laps.parquet")
    rsm = RaceStateManager(raw, OUR_DRIVER, "McLaren", gp_name="Monaco", year=2025)

    anchored, errors = 0, []
    for lap in range(1, rsm.total_laps + 1):
        state = rsm.get_driver_state(lap)
        if not state or state.get("lap_time_s") is None:
            continue
        previous = state.get("prev_lap_time")
        if previous is None:
            continue
        anchored += 1
        errors.append(abs(previous - state["lap_time_s"]))

    assert anchored >= 50, f"only {anchored} laps anchored; the reconstruction is not firing"
    # 8.0 is chosen against the data, not picked to pass. Measured worst anchor error
    # on the real parquets: Monaco 4.522, Silverstone 4.266, Melbourne 2.716, Monza
    # 0.884 — so this leaves ~1.8x headroom over the worst real lap while still
    # killing the mutant it exists for. A naive `lap n - 1` shift anchors the lap
    # after a stop on the out-lap, which is ~22 s out; the band this replaced was
    # 25.0 and let that mutant through, so the assertion passed for the wrong reason
    # until the S4 gate mutated it.
    assert max(errors) < 8.0, "an out-lap or a cross-stint lap leaked in as the anchor"
    assert sorted(errors)[len(errors) // 2] < 2.0, (
        "median anchor error above 2 s at Monaco, where consecutive green laps sit "
        "within a few tenths — the shift is reaching the wrong lap"
    )
