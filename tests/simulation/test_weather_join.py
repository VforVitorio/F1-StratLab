"""Check decision weather against the latest raw sample available at each lap."""

from __future__ import annotations

import gc
from pathlib import Path

import pandas as pd
import pytest

from src.simulation.race_state_manager import RaceStateManager
from src.simulation.replay_engine import RaceReplayEngine

ROOT = Path(__file__).parent.parent.parent
_RAW = ROOT / "data" / "raw" / "2025"
_RACES = ("Shanghai", "Lusail", "Las_Vegas")
_HAS_DATA = all((_RAW / race / "weather.parquet").exists() for race in _RACES)
needs_race_data = pytest.mark.skipif(not _HAS_DATA, reason="raw 2025 races absent")

_READINGS = {
    "air_temp": "AirTemp",
    "track_temp": "TrackTemp",
    "humidity": "Humidity",
    "wind_speed": "WindSpeed",
    "rainfall": "Rainfall",
}


@needs_race_data
@pytest.mark.data
@pytest.mark.parametrize("race", _RACES)
def test_the_served_weather_equals_the_latest_observed_sample_cell_for_cell(race):
    """Compare every reading, including missing values, to the raw past sample."""
    race_dir = _RAW / race
    laps = pd.read_parquet(race_dir / "laps.parquet")
    weather = pd.read_parquet(race_dir / "weather.parquet").sort_values("Time", kind="stable")
    ours = laps[laps["Driver"] == "NOR"].set_index("LapNumber")
    engine = RaceReplayEngine(race_dir, "NOR", "McLaren", interval_seconds=0)

    compared = 0
    for state in engine.replay():
        lap = state["lap_number"]
        if lap not in ours.index:
            continue
        observed = weather[weather["Time"] <= ours.loc[lap, "Time"]]
        assert not observed.empty, (race, lap)
        expected = observed.iloc[-1]
        for served_key, raw_key in _READINGS.items():
            value = expected[raw_key]
            assert state["weather"][served_key] == (value if pd.notna(value) else None)
        assert state["weather"]["track_temp_start"] == observed.iloc[0]["TrackTemp"]
        compared += 1
    assert compared == len(ours) > 0


@needs_race_data
@pytest.mark.data
@pytest.mark.parametrize(("lap", "column", "value"), [(2, "Humidity", 75.0), (36, "AirTemp", 30.0)])
def test_lusail_ignores_a_perturbed_future_sample_after_a_seek(lap, column, value):
    """Recreate the two real future samples that reached strategy inputs in #1539."""
    race_dir = _RAW / "Lusail"
    laps = pd.read_parquet(race_dir / "laps.parquet")
    weather = pd.read_parquet(race_dir / "weather.parquet")
    cutoff = laps.loc[laps["Driver"].eq("NOR") & laps["LapNumber"].eq(lap), "Time"].iloc[0]
    future_index = (weather["Time"] - cutoff).abs().idxmin()
    assert weather.loc[future_index, "Time"] > cutoff
    assert weather.loc[future_index, column] != value

    manager = RaceStateManager(laps, "NOR", "McLaren", "Lusail", 2025, scheduled_laps=57)
    raw_prefix = laps[laps["LapNumber"] <= lap]
    weather_prefix = weather[weather["Time"] <= cutoff]
    restarted = RaceStateManager(raw_prefix, "NOR", "McLaren", "Lusail", 2025, scheduled_laps=57)
    expected = restarted.get_lap_state(lap, weather_prefix)
    assert expected == manager.get_lap_state(lap, weather)

    weather.loc[future_index, column] = value
    later_cutoff = laps.loc[laps["Driver"].eq("NOR") & laps["LapNumber"].eq(lap + 1), "Time"].iloc[
        0
    ]
    later_weather = weather[weather["Time"] <= later_cutoff]
    latest = later_weather.loc[later_weather["Time"].idxmax()]
    served_key = {"AirTemp": "air_temp", "Humidity": "humidity"}[column]
    assert manager.get_weather_state(lap + 1, weather)[served_key] == latest[column]
    assert manager.get_lap_state(lap, weather) == expected


@needs_race_data
@pytest.mark.data
def test_the_lookup_is_not_the_proportional_index_it_replaced():
    """Shanghai distinguishes the session-time lookup from the old row fraction."""
    race_dir = _RAW / "Shanghai"
    weather = pd.read_parquet(race_dir / "weather.parquet")
    engine = RaceReplayEngine(race_dir, "NOR", "McLaren", interval_seconds=0)
    differing = 0
    for state in engine.replay():
        track_temp = state["weather"]["track_temp"]
        if track_temp is None:
            continue
        fraction = (state["lap_number"] - 1) / max(engine.total_laps - 1, 1)
        old_row = weather.iloc[int(fraction * (len(weather) - 1))]
        if abs(track_temp - old_row["TrackTemp"]) > 1e-9:
            differing += 1
    assert differing > 0


@needs_race_data
@pytest.mark.data
def test_a_second_weather_frame_is_not_served_the_first_ones_alignment():
    """The cache is keyed on the FRAME, not on `id()`, which a dead object releases.

    Reproduced on the second trial before the fix: read frame A, serve a lap, let A die,
    read a shifted frame B, and CPython hands B the same id, so B's lap came back with A's
    temperature. Silent, no error, no log. Today's callers hold one frame for the race so
    it could not fire, but the promise this method makes is per-ARGUMENT.
    """
    race_dir = _RAW / "Lusail"
    laps = pd.read_parquet(race_dir / "laps.parquet")
    manager = RaceStateManager(laps, "NOR", "McLaren", "Lusail", 2025)

    first = pd.read_parquet(race_dir / "weather.parquet")
    served_first = manager.get_weather_state(10, first)["track_temp"]
    del first
    gc.collect()

    second = pd.read_parquet(race_dir / "weather.parquet")
    second["TrackTemp"] = second["TrackTemp"] + 50.0
    served_second = manager.get_weather_state(10, second)["track_temp"]

    assert served_second == pytest.approx(served_first + 50.0), (
        f"the second frame was served {served_second} where {served_first + 50.0} is "
        f"correct: the cache is keyed on something a dead object can release"
    )


@needs_race_data
@pytest.mark.data
def test_a_lap_our_driver_never_ran_reports_no_weather_at_all():
    """After a retirement the replay keeps running; it must not invent a reading.

    This branch used to serve `weather_df.iloc[0]`, the session's FIRST sample, under a
    docstring calling it "a real gap rather than a substituted reading". Over 405 real
    fallback laps it was 2.67 C off on average and up to 8.9, with the rain flag wrong on
    92 of them: worse, on that territory, than the lookup this whole fix replaced.
    """
    race_dir = _RAW / "Lusail"
    laps = pd.read_parquet(race_dir / "laps.parquet")
    weather = pd.read_parquet(race_dir / "weather.parquet")

    total = int(laps["LapNumber"].max())
    retired = [
        drv for drv, rows in laps.groupby("Driver") if int(rows["LapNumber"].max()) < total - 1
    ]
    assert retired, "no retirement in this race, so this test would hold vacuously"

    manager = RaceStateManager(laps, retired[0], "Unknown", "Lusail", 2025)
    state = manager.get_weather_state(total, weather)

    assert state["track_temp"] is None
    assert state["air_temp"] is None
    assert state["track_temp_start"] is None
