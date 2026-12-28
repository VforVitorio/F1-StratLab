"""Regression tests for the race state available at the decision cutoff."""

import pandas as pd
import pytest

from src.simulation.race_state_manager import RaceStateManager


def _raw_laps():
    return pd.DataFrame(
        {
            "Driver": ["NOR"] * 6,
            "LapNumber": [1, 2, 3, 4, 5, 6],
            "LapTime": pd.to_timedelta([60] * 6, unit="s"),
            "Time": pd.to_timedelta([60, 120, 180, 240, 300, 360], unit="s"),
            "Position": [1] * 6,
            "Compound": ["HARD"] * 6,
            "TrackStatus": ["1"] * 6,
            "TyreLife": [None, 5.0, 6.0, 2.0, None, 1.0],
            "Stint": [1, 1, 1, 1, 1, 2],
            "FuelLoad": [0.1] * 6,
        }
    )


def _weather():
    return pd.DataFrame(
        {
            "Time": pd.to_timedelta([121, 120, 120], unit="s"),
            "AirTemp": [30.0, 25.0, 26.0],
            "TrackTemp": [42.0, 29.0, 33.0],
            "Humidity": [89.0, 51.0, 55.0],
            "WindSpeed": [7.0, 1.1, 1.5],
            "Rainfall": [False, False, True],
        },
        index=[90, 30, 30],
    )


def test_weather_is_unknown_before_any_visible_sample_or_without_a_driver_time():
    laps = _raw_laps().assign(AirTemp=30.0, TrackTemp=42.0, Humidity=89.0, Rainfall=True)
    laps.loc[laps["LapNumber"].eq(4), "Time"] = pd.NaT
    rsm = RaceStateManager(laps, "NOR", "McLaren")
    weather = _weather()
    unknown = {
        "track_status": "1",
        "air_temp": None,
        "track_temp": None,
        "humidity": None,
        "wind_speed": None,
        "rainfall": None,
        "track_temp_start": None,
    }

    assert rsm.get_weather_state(1, weather) == unknown
    assert rsm.get_weather_state(1, weather.iloc[:0]) == unknown
    assert rsm.get_weather_state(1) == {"track_status": "1"}
    assert rsm.get_weather_state(4, weather) == unknown
    assert rsm.get_weather_state(2, weather) == {
        "track_status": "1",
        "air_temp": 26.0,
        "track_temp": 33.0,
        "humidity": 55.0,
        "wind_speed": 1.5,
        "rainfall": True,
        "track_temp_start": 33.0,
    }
    assert rsm.get_weather_state(3, weather)["wind_speed"] == 7.0
    assert rsm.get_weather_state(3, weather)["track_temp_start"] == 33.0


def test_a_same_size_weather_correction_updates_the_snapshot_and_session_start():
    rsm = RaceStateManager(_raw_laps(), "NOR", "McLaren")
    weather = _weather()
    earlier = rsm.get_weather_state(2, weather)
    weather.iloc[2, weather.columns.get_loc("WindSpeed")] = 8.0
    weather.iloc[2, weather.columns.get_loc("TrackTemp")] = 37.0
    assert rsm.get_weather_state(2, weather) == {
        **earlier,
        "wind_speed": 8.0,
        "track_temp": 37.0,
        "track_temp_start": 37.0,
    }

    weather.iloc[2, weather.columns.get_loc("Time")] = pd.Timedelta(seconds=122)
    assert rsm.get_weather_state(2, weather)["wind_speed"] == 1.1
    assert rsm.get_weather_state(3, weather)["wind_speed"] == 8.0
    assert rsm.get_weather_state(2, weather)["track_temp_start"] == 29.0


def test_stint_baselines_use_only_observed_ages_and_schedule_is_independent_of_prefix():
    laps = _raw_laps().iloc[::-1]
    rsm = RaceStateManager(laps, "NOR", "McLaren", scheduled_laps=10)
    prefix = laps[laps["LapNumber"] <= 3].assign(FuelLoad=0.0)
    restarted = RaceStateManager(prefix, "NOR", "McLaren", scheduled_laps=10)
    baseline = "stint_baseline_tyre_life"

    assert [rsm.get_driver_state(lap)[baseline] for lap in range(1, 7)] == [None, 5, 5, 2, 2, 1]
    assert (rsm.total_laps, restarted.total_laps) == (6, 3)
    assert rsm.get_session_meta()["total_laps"] == restarted.get_session_meta()["total_laps"] == 10
    assert restarted.get_lap_state(3) == rsm.get_lap_state(3)
    assert restarted.get_driver_state(3)["fuel_load"] == pytest.approx(0.7)
    assert RaceStateManager(prefix, "NOR", "McLaren").get_session_meta()["total_laps"] == 3
