"""Race-level aggregation and temporal split for N14."""

import pandas as pd
import pytest

from src.strategy.eval.sc_prior import add_sc_prior


def test_prior_counts_races_once_and_excludes_the_current_season():
    laps = pd.DataFrame(
        [
            (2025, "a", 0, 1),
            (2023, "a", 0, 0),
            (2023, "a", 0, 1),
            (2023, "a", 0, 1),
            (2023, "b", 0, 0),
            (2023, "c", 1, 1),
            (2024, "a", 0, 0),
            (2024, "b", 2, 1),
        ],
        columns=["year", "race_id", "circuit_cluster", "sc_within_5_laps"],
    )
    expected = [0.3333, 0.15, 0.15, 0.15, 0.15, 0.15, 0.5, 0.15]
    assert add_sc_prior(laps)["circuit_sc_rate"].tolist() == expected
    laps.loc[0, "sc_within_5_laps"] = 0
    assert add_sc_prior(laps.iloc[::-1])["circuit_sc_rate"].tolist() == expected[::-1]

    laps.loc[2, "circuit_cluster"] = 1
    with pytest.raises(ValueError, match="multiple circuit clusters"):
        add_sc_prior(laps)
