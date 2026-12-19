"""Seasonal race-level prior for the N14 safety car classifier."""

import pandas as pd

SC_PRIOR_DEFINITION = (
    "Fraction of earlier races in the same circuit cluster with at least one "
    "positive sc_within_5_laps label. Each represented race counts once. "
    "Use 0.15 without history and round to four decimal places."
)


def add_sc_prior(labeled: pd.DataFrame) -> pd.DataFrame:
    """Replace the legacy circuit_sc_rate column without changing lap order or labels."""
    keys = ["year", "race_id", "circuit_cluster"]
    target = "sc_within_5_laps"
    if labeled[keys].isna().any().any() or not labeled[target].isin([0, 1]).all():
        raise ValueError("Expected complete race keys and binary five-lap labels")

    races = labeled.groupby(keys, as_index=False)[target].max()
    if races.duplicated(["year", "race_id"]).any():
        raise ValueError("A race cannot belong to multiple circuit clusters")

    result = labeled.copy()
    result["circuit_sc_rate"] = 0.15
    for year in sorted(races["year"].unique()):
        prior = races.loc[races["year"] < year]
        rates = prior.groupby("circuit_cluster")[target].mean()
        current = result["year"] == year
        clusters = result.loc[current, "circuit_cluster"]
        result.loc[current, "circuit_sc_rate"] = clusters.map(rates).fillna(0.15).round(4)
    return result
