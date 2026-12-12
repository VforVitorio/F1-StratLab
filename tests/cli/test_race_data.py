"""Exercise CLI data preparation with local parquet snapshots."""

import pandas as pd
import pytest

from scripts.cli import race_data


def _write_race(race_dir, elapsed_seconds, *, year=2025):
    race_dir.mkdir(parents=True)
    total_laps = len(elapsed_seconds)
    pd.DataFrame(
        {
            "Driver": ["NOR"] * total_laps,
            "Team": ["McLaren"] * total_laps,
            "LapNumber": range(1, total_laps + 1),
            "LapTime": pd.to_timedelta([90] * total_laps, unit="s"),
            "Time": pd.to_timedelta(elapsed_seconds, unit="s"),
            "Position": [1] * total_laps,
            "Compound": ["MEDIUM"] * total_laps,
            "TyreLife": range(1, total_laps + 1),
            "TrackStatus": ["1"] * total_laps,
        }
    ).to_parquet(race_dir / "laps.parquet")
    (race_dir / "metadata.json").write_text(
        f'{{"gp_name": "Miami", "year": {year}}}', encoding="utf-8"
    )


@pytest.fixture
def race_inputs(tmp_path, monkeypatch):
    data_root = tmp_path / "cache"
    _write_race(data_root / "raw" / "2024" / "Miami_Gardens", [83, 171, 264], year=2024)
    _write_race(data_root / "raw" / "2025" / "Miami_Gardens", [91, 182, 276])
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))

    race_dir = tmp_path / "selected" / "Miami_Gardens"
    _write_race(race_dir, [90, 180, 270, 360])
    featured_path = tmp_path / "selected-laps.parquet"
    pd.DataFrame(
        {
            "GP_Name": ["Miami"] * 3,
            "Driver": ["NOR"] * 3,
            "Year": [2025] * 3,
            "LapNumber": [1, 2, 3],
        }
    ).to_parquet(featured_path)
    return {"race_dir": race_dir, "featured_path": featured_path}


def test_load_race_data_restores_selected_year_and_looks_up_canonical_tyres(race_inputs):
    race = race_data.load_race_data(
        **race_inputs, year=2025, driver="NOR", team="McLaren", interval_seconds=0
    )

    assert race.laps_df["Time_s"].tolist() == [91.0, 182.0, 276.0]
    assert race.laps_df["TrackStatus"].tolist() == ["1", "1", "1"]
    assert race.tyre_allocation == {"HARD": "C3", "MEDIUM": "C4", "SOFT": "C5"}


@pytest.mark.parametrize(
    ("lap_range", "expected_bounds"),
    [((2, 2), (2, 2)), ((2, 3), (2, 3)), (None, (1, 4))],
)
def test_load_race_data_builds_one_replay_with_inclusive_bounds(
    race_inputs, monkeypatch, lap_range, expected_bounds
):
    real_engine = race_data.RaceReplayEngine
    calls = []

    def record_replay(*args, **kwargs):
        calls.append((args, kwargs))
        return real_engine(*args, **kwargs)

    monkeypatch.setattr(race_data, "RaceReplayEngine", record_replay)
    race = race_data.load_race_data(
        **race_inputs,
        year=2025,
        driver="NOR",
        team="McLaren",
        interval_seconds=0.25,
        lap_range=lap_range,
    )

    assert calls == [((race_inputs["race_dir"], "NOR", "McLaren"), {"interval_seconds": 0.25})]
    assert race.replay.interval == 0.25
    assert (race.lap_start, race.lap_end) == expected_bounds
    assert race.replay.total_laps == 4
    first_lap = next(race.replay.replay())
    assert first_lap["driver"]["driver"] == "NOR"
    assert first_lap["driver"]["team"] == "McLaren"


def test_missing_tyre_file_has_no_allocation(race_inputs, monkeypatch, tmp_path):
    monkeypatch.setattr(race_data, "_TYRE_ALLOCATION_PATH", tmp_path / "missing.json")
    race = race_data.load_race_data(
        **race_inputs, year=2025, driver="NOR", team="McLaren", interval_seconds=0
    )

    assert race.tyre_allocation == {}
