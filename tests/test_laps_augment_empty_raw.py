"""Empty raw laps leave the featured and decision data usable."""

import pandas as pd

from src.f1_strat_manager.laps_augment import augment_featured_laps


def test_empty_raw_parquet_skips_stint_repair_and_can_be_reloaded(tmp_path):
    race = tmp_path / "raw" / "2025" / "Lusail"
    race.mkdir(parents=True)
    path = race / "laps.parquet"
    featured = pd.DataFrame(
        {"GP_Name": ["Lusail"], "Driver": ["PIA"], "LapNumber": [2], "LapTime_s": [87.15]}
    )
    raw = pd.DataFrame(
        {
            "Driver": ["PIA"],
            "LapNumber": [2],
            "Time": [pd.Timedelta(seconds=3696.542)],
            "TrackStatus": ["1"],
            "Stint": [1],
            "Compound": ["MEDIUM"],
            "TyreLife": [2],
            "PitInTime": pd.to_timedelta([None]),
        }
    )
    raw.iloc[:0].to_parquet(path)

    pd.testing.assert_frame_equal(augment_featured_laps(featured, 2025, tmp_path), featured)

    raw.to_parquet(path)
    recovered = augment_featured_laps(featured, 2025, tmp_path)
    assert recovered["Time_s"].tolist() == [3696.542]
    assert recovered["TrackStatus"].tolist() == ["1"]
