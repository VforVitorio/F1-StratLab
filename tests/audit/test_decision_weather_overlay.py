"""Replay weather reaches inference at the row finish or the driver's cutoff."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from src.f1_strat_manager.laps_augment import augment_featured_laps
from src.f1_strat_manager.weather_restore import WEATHER_COLUMNS


@pytest.fixture
def weather_race(tmp_path):
    race_dir = tmp_path / "raw" / "2025" / "Lusail"
    race_dir.mkdir(parents=True)
    raw = pd.DataFrame(
        {
            "Driver": ["NOR", "VER", "LEC", "NOR", "VER", "LEC", "BOT"],
            "LapNumber": [1, 1, 1, 2, 2, 2, 2],
            "Time": pd.to_timedelta([30, 40, 10, 65, 180, 47, None], unit="s"),
            "TrackStatus": "1",
        }
    )
    raw.to_parquet(race_dir / "laps.parquet")
    source = race_dir / "weather.parquet"
    pd.DataFrame(
        {
            "Time": pd.to_timedelta([20, 35, 55, 55, 75], unit="s"),
            "AirTemp": [10, 15, 19, 20, 30],
            "TrackTemp": [21, 25, 31, 32, 43],
            "Humidity": [51, 55, 61, 62, 73],
            "Rainfall": [False, False, True, True, False],
        }
    ).to_parquet(source)
    # NOR's lap 1 is absent from the featured data, as on timing-filtered race laps.
    featured = raw.loc[1:, ["Driver", "LapNumber"]].assign(
        GP_Name="Lusail", Year=2025, AirTemp=99, TrackTemp=98, Humidity=97, Rainfall=1
    )
    return featured, source, tmp_path


def decision_frame(monkeypatch, laps, driver, lap, year=2025):
    from src.strategy.inference import engine, no_llm

    state = SimpleNamespace(driver=driver, lap=lap, rcm_events=[])
    snapshot = {"session_meta": {"gp_name": "Lusail", "year": year}}
    monkeypatch.setattr(no_llm, "run_no_llm_lap", lambda _state, frame, *_: frame)
    return engine.run_lap(state, laps, snapshot, profile="no-llm").set_index(
        ["Driver", "LapNumber"]
    )


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_weather_overlay_is_capped_and_survives_parquet_roundtrip(monkeypatch, weather_race):
    featured, _, root = weather_race
    laps = augment_featured_laps(featured, 2025, data_root=root)
    columns = list(WEATHER_COLUMNS)
    pd.testing.assert_frame_equal(laps[columns], featured[columns].reset_index(drop=True))

    early = decision_frame(monkeypatch, laps, "NOR", 1)
    assert early.loc[("VER", 1), columns].tolist() == [10, 21, 51, 0]
    assert early.loc[("LEC", 1), columns].isna().all()
    later = decision_frame(monkeypatch, laps, "NOR", 2)
    assert later.loc[("VER", 1), columns].tolist() == [15, 25, 55, 0]
    assert later.loc[("VER", 2), columns].tolist() == [20, 32, 62, 1]
    assert later.loc[("LEC", 2), columns].tolist() == [15, 25, 55, 0]
    assert later.loc[("BOT", 2), columns].isna().all()
    pd.testing.assert_frame_equal(early, decision_frame(monkeypatch, laps, "NOR", 1))

    path = root / "augmented.parquet"
    laps.to_parquet(path)
    recovered = pd.read_parquet(path)
    pd.testing.assert_frame_equal(later, decision_frame(monkeypatch, recovered, "NOR", 2))
    pd.testing.assert_frame_equal(laps[columns], featured[columns].reset_index(drop=True))


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_missing_source_or_unreliable_cutoff_clears_all_prefilled_weather(
    monkeypatch, weather_race
):
    featured, source, root = weather_race
    laps = augment_featured_laps(featured, 2025, data_root=root)
    for frame, driver, year in (
        (laps, "BOT", 2025),
        (laps, "NOR", 2024),
        (laps.assign(Year=2024), "NOR", 2024),
    ):
        assert (
            decision_frame(monkeypatch, frame, driver, 2, year)[list(WEATHER_COLUMNS)]
            .isna()
            .all()
            .all()
        )

    source.unlink()
    laps = augment_featured_laps(featured, 2025, data_root=root)
    assert laps["AirTemp"].eq(99).all()
    assert decision_frame(monkeypatch, laps, "NOR", 2)[list(WEATHER_COLUMNS)].isna().all().all()
