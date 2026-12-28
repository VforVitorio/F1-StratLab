"""Check prior-stop counting and parity with the N06 training feature."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent.parent
_RACES = ("Lusail", "Melbourne", "Monza", "Silverstone")
_HAS_DATA = (ROOT / "data" / "processed" / "laps_featured_2025.parquet").exists() and all(
    (ROOT / "data" / "raw" / "2025" / race / "laps.parquet").exists() for race in _RACES
)


def _manager(pit_laps: list[int], *, rival_pit_laps: tuple[int, ...] = ()):
    """A RaceStateManager over a hand-built race where our driver pits on given laps."""
    from src.simulation.race_state_manager import RaceStateManager

    drivers = [("NOR", "4", "McLaren", pit_laps)]
    if rival_pit_laps:
        drivers.append(("VER", "1", "Red Bull", rival_pit_laps))
    rows = [
        {
            "Driver": driver,
            "DriverNumber": number,
            "LapNumber": lap,
            "LapTime_s": 90.0,
            "LapTime": pd.Timedelta(seconds=90),
            "Time": pd.Timedelta(seconds=90 * lap),
            "TrackStatus": "1",
            "Position": position,
            "Compound": "MEDIUM",
            "TyreLife": lap,
            "Stint": 1,
            "PitInTime": pd.Timedelta(seconds=1) if lap in stops else pd.NaT,
            "Team": team,
        }
        for position, (driver, number, team, stops) in enumerate(drivers, start=1)
        for lap in range(1, 11)
    ]
    return RaceStateManager(pd.DataFrame(rows), "NOR", "McLaren")


# --- the rule itself, hermetic -----------------------------------------------


def test_before_the_first_stop_it_counts_from_the_start():
    """N01's fallback: no previous stop means the lap number itself."""
    rsm = _manager(pit_laps=[])

    assert rsm.laps_since_pit(1) == 1
    assert rsm.laps_since_pit(7) == 7


def test_after_a_stop_it_counts_from_that_stop():
    rsm = _manager(pit_laps=[4])

    assert rsm.laps_since_pit(4) == 4, "the pit lap itself has no EARLIER stop"
    assert rsm.laps_since_pit(5) == 1
    assert rsm.laps_since_pit(9) == 5


def test_only_the_most_recent_stop_counts():
    rsm = _manager(pit_laps=[3, 7])

    assert rsm.laps_since_pit(6) == 3
    assert rsm.laps_since_pit(8) == 1


def test_a_rivals_stop_does_not_reset_our_counter():
    """The single-driver boundary: this is our car's pit history, nobody else's."""
    rsm = _manager(pit_laps=[], rival_pit_laps=(3,))
    assert rsm.laps_since_pit(6) == 6, "VER's stop must not reset NOR's counter"


# --- the value that actually reaches the model -------------------------------


@pytest.mark.data
@pytest.mark.skipif(not _HAS_DATA, reason="featured parquet or raw races absent")
def test_the_emitted_value_matches_the_trained_column_and_tyre_life_does_not():
    from src.f1_strat_manager.data_cache import get_data_root
    from src.simulation.replay_engine import RaceReplayEngine

    featured = pd.read_parquet(
        get_data_root() / "processed" / "laps_featured_2025.parquet",
        columns=["GP_Name", "Driver", "LapNumber", "LapsSincePitStop", "TyreLife"],
    )

    total = matched_new = matched_old = 0
    for race in _RACES:
        engine = RaceReplayEngine(
            get_data_root() / "raw" / "2025" / race, "NOR", "McLaren", interval_seconds=0
        )
        emitted = {
            state["lap_number"]: (
                state["driver"].get("laps_since_pit"),
                state["driver"].get("tyre_life"),
            )
            for state in engine.replay()
        }
        ours = featured[(featured.GP_Name == race) & (featured.Driver == "NOR")]
        race_comparisons = 0
        for row in ours.itertuples(index=False):
            pair = emitted.get(int(row.LapNumber))
            if pair is None:
                continue
            race_comparisons += 1
            matched_new += pair[0] == row.LapsSincePitStop
            matched_old += pair[1] == row.LapsSincePitStop

        assert race_comparisons > 0, f"{race}: no comparable laps"
        total += race_comparisons
    assert matched_new == total, (
        f"laps_since_pit matches the trained column on {matched_new}/{total} laps; "
        f"the whole point is that it reproduces N01's rule exactly"
    )
    assert matched_old < total, (
        "TyreLife matched the trained column everywhere, so this change fixed nothing "
        "on the measured races and the claim behind it needs re-checking"
    )
