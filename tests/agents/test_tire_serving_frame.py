"""Match N26's cluster, predecessor, degradation and timing features to their training definitions."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

ROOT = Path(__file__).parent.parent.parent
_TIREDEG = ROOT / "data" / "processed" / "laps_tiredeg.parquet"
_CLUSTERS = ROOT / "data" / "processed" / "circuit_clustering"

# EVERY test here, including the ones that only exercise a pure helper. Importing
# `tire_agent` reads `data/models/tire_degradation/routing_config.json` at module import,
# so a "hermetic" test that touches one of its functions is not hermetic at all: the three
# below were written as if they were and went red on CI immediately. Naming the artefact
# the import needs, rather than the artefact the test body reads, is the same guard-shape
# defect #798 documented.
pytestmark = pytest.mark.skipif(
    not _HAS_MODELS, reason="importing tire_agent reads data/models/ (HF, not git)"
)


def _constants() -> dict[int, float]:
    from src.agents.tire_agent import TireAgentConfig

    return TireAgentConfig._TRAINED_CLUSTER_MEAN_LAP_S


# --- the trained constants, re-derived rather than re-read --------------------


@pytest.mark.data
@pytest.mark.skipif(not _TIREDEG.exists(), reason="laps_tiredeg absent")
def test_the_cluster_means_are_the_ones_n04_subtracted():
    """A hardcoded constant is a claim about the artefact; this re-derives it."""
    laps = pd.read_parquet(
        _TIREDEG, columns=["Cluster", "LapTime_s", "lap_time_vs_cluster_mean"]
    ).dropna()
    implied = laps.assign(mean_lap=laps["LapTime_s"] - laps["lap_time_vs_cluster_mean"])

    by_cluster = implied.groupby("Cluster")["mean_lap"]
    assert by_cluster.nunique().eq(1).all(), (
        "the implied cluster mean is not constant within a cluster, so "
        "lap_time_vs_cluster_mean is not LapTime_s minus a per-cluster constant"
    )

    constants = _constants()
    for cluster, value in by_cluster.first().items():
        assert int(cluster) in constants, f"cluster {cluster} has no declared constant"
        assert constants[int(cluster)] == pytest.approx(float(value), abs=1e-6), (
            f"cluster {cluster}: declared {constants[int(cluster)]}, artefact says {value}"
        )


@pytest.mark.data
@pytest.mark.skipif(not _TIREDEG.exists(), reason="laps_tiredeg absent")
def test_the_served_cluster_delta_reproduces_the_trained_column_exactly():
    """The effect, over every 2025 row the artefact carries."""
    laps = pd.read_parquet(
        _TIREDEG, columns=["Year", "Cluster", "LapTime_s", "lap_time_vs_cluster_mean"]
    ).dropna(subset=["LapTime_s", "lap_time_vs_cluster_mean"])
    rows = laps[laps["Year"] == 2025]
    assert len(rows) > 0, "no 2025 rows: this would hold vacuously"

    served = rows["LapTime_s"] - rows["Cluster"].map(_constants())
    assert np.abs(served - rows["lap_time_vs_cluster_mean"]).max() == pytest.approx(0.0, abs=1e-9)


@pytest.mark.data
@pytest.mark.skipif(
    not (
        _TIREDEG.is_file()
        and (_CLUSTERS / "circuit_clusters_k4.parquet").is_file()
        and (_CLUSTERS / "circuit_clusters_k4_2025.parquet").is_file()
    ),
    reason="cluster artefacts absent",
)
def test_the_agent_reads_the_cluster_family_the_tcn_trained_on():
    """Pooled, not 2025. The two disagree, and the disagreement is the bug."""
    from src.agents.tire_agent import CFG

    trained = (
        pd.read_parquet(_TIREDEG, columns=["GP_Name", "Year", "Cluster"])
        .query("Year == 2025")
        .drop_duplicates("GP_Name")[["GP_Name", "Cluster"]]
    )
    pooled = pd.read_parquet(
        _CLUSTERS / "circuit_clusters_k4.parquet", columns=["GP_Name", "Cluster"]
    )
    season = pd.read_parquet(
        _CLUSTERS / "circuit_clusters_k4_2025.parquet", columns=["GP_Name", "Cluster"]
    )

    against_pooled = trained.merge(pooled, on="GP_Name", suffixes=("_t", "_m"))
    against_season = trained.merge(season, on="GP_Name", suffixes=("_t", "_m"))

    assert len(against_pooled) == len(against_season) == len(trained) > 0
    for gp, cluster in trained.itertuples(index=False):
        assert CFG.cluster_for(gp) == cluster, gp
    assert (against_pooled["Cluster_t"] == against_pooled["Cluster_m"]).all(), (
        "the pooled map no longer matches what the TCN trained on"
    )
    assert not (against_season["Cluster_t"] == against_season["Cluster_m"]).all(), (
        "the two cluster families now agree everywhere, so this test can no longer tell "
        "them apart and the loader could be repointed unnoticed"
    )


# --- the three shift/alias fixes, hermetic -----------------------------------


def test_degradation_follows_n04s_conventions():
    """Unshifted, NaN where training had none, and clipped. All three, on one frame."""
    from src.agents.tire_agent import _add_degradation_rate

    frame = pd.DataFrame(
        {
            "TyreLife": range(1, 9),
            "FuelAdjustedLapTime": [90.0, 90.2, 90.5, 90.9, 91.4, 92.0, 92.7, 93.5],
        }
    )
    out = _add_degradation_rate(frame.copy())

    assert pd.isna(out["DegradationRate"].iloc[0]), "index 0 must be NaN, not a zero reading"
    assert pd.isna(out["DegAcceleration"].iloc[1]), (
        "index 1 of the acceleration must be NaN: N04 needs both neighbours and deg[0] is NaN"
    )
    # Unshifted: the second lap carries its own slope, not the first lap's absence.
    assert not pd.isna(out["DegradationRate"].iloc[1])


def test_degradation_is_clipped_to_the_trained_range():
    """N04 clips both to [-2, 2] s/lap; without it the TCN eats out-of-range values."""
    from src.agents.tire_agent import _add_degradation_rate

    # A lap-time collapse steep enough to blow past the clip.
    frame = pd.DataFrame(
        {"TyreLife": [1, 2, 3, 4], "FuelAdjustedLapTime": [90.0, 100.0, 120.0, 150.0]}
    )
    out = _add_degradation_rate(frame.copy())

    assert out["DegradationRate"].max() <= 2.0
    assert out["DegradationRate"].min() >= -2.0
    assert out["DegAcceleration"].max() <= 2.0


def test_a_missing_predecessor_stays_missing():
    """N10's scaler does fillna(0), so training saw a raw zero, not a repeat of the lap."""
    from src.agents.tire_agent import _add_prev_cols

    frame = pd.DataFrame({"LapTime_s": [90.0, 91.0], "SpeedFL": [300.0, 301.0]})
    for col in ("SpeedI1", "SpeedI2", "SpeedST", "TyreLife"):
        frame[col] = [1.0, 2.0]

    out = _add_prev_cols(frame.copy())

    assert pd.isna(out["Prev_LapTime"].iloc[0]), (
        "the first row was filled with its own value, which is what training did not do"
    )
    assert out["Prev_LapTime"].iloc[1] == pytest.approx(90.0)


def test_an_existing_laps_since_pit_is_not_overwritten_by_tyre_life():
    """They are different quantities and the artefacts carry the real one."""
    from src.agents.tire_agent import _add_timing_cols

    frame = pd.DataFrame(
        {
            "LapTime_s": [90.0, 91.0],
            "Sector1_s": [30.0, 30.0],
            "Sector2_s": [30.0, 30.0],
            "Sector3_s": [30.0, 31.0],
            "TyreLife": [12, 13],
            "LapsSincePitStop": [3, 4],
        }
    )
    out = _add_timing_cols(frame.copy())

    assert list(out["LapsSincePitStop"]) == [3, 4], "the real column was stomped with TyreLife"


@pytest.mark.data
@pytest.mark.skipif(not _TIREDEG.exists(), reason="laps_tiredeg absent")
def test_both_degradation_columns_reproduce_the_trained_artefact():
    """The test whose ABSENCE let three defects ship at once."""
    from src.agents.tire_agent import _add_degradation_rate

    laps = pd.read_parquet(
        _TIREDEG,
        columns=[
            "GP_Name",
            "Year",
            "DriverNumber",
            "Stint",
            "LapNumber",
            "TyreLife",
            "FuelAdjustedLapTime",
            "DegradationRate",
            "DegAcceleration",
        ],
    )
    rows = laps[laps["Year"] == 2025]
    assert len(rows) > 0, "no 2025 rows: this would hold vacuously"

    compared = 0
    mismatches: list[str] = []
    for keys, stint in rows.groupby(["GP_Name", "DriverNumber", "Stint"]):
        stint = stint.sort_values("LapNumber")
        if len(stint) < 2:
            continue
        served = _add_degradation_rate(stint.copy())
        for column in ("DegradationRate", "DegAcceleration"):
            ours = served[column].to_numpy(dtype=float)
            trained = stint[column].to_numpy(dtype=float)
            equal = np.isclose(ours, trained, atol=1e-9, equal_nan=True)
            bad = np.count_nonzero(~equal)
            compared += len(ours)
            if bad:
                mismatches.append(f"{keys} {column}: {bad} rows")

    assert compared > 0, "nothing compared"
    assert mismatches == [], f"{len(mismatches)} stint/column pairs diverge: {mismatches[:5]}"
