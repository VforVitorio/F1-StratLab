"""Preserve N25 bootstrap samples and percentiles while batching model calls."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.agents.pace_agent import _NOISE_PCT, PaceAgent

NOISE_COLS = (
    "Prev_LapTime",
    "Prev_SpeedST",
    "mean_sector_speed",
    "AirTemp",
    "TrackTemp",
    "TyreLife",
)

# One extra column that must never be perturbed, so a rewrite that widens the
# noise set fails here rather than in a Monte Carlo golden six files away.
COLUMNS = (*NOISE_COLS, "Stint")

BASE_ROW = {
    "Prev_LapTime": 86.4,
    "Prev_SpeedST": 291.0,
    "mean_sector_speed": 210.0,
    "AirTemp": 24.0,
    "TrackTemp": 31.0,
    "TyreLife": 12.0,
    "Stint": 2.0,
}

# Pinned against the pre-batch loop, run on this stub with seed 42 and n=200.
GOLDEN_P10 = 84.28866555452777
GOLDEN_P90 = 89.13041064831987


class RecordingModel:
    """A predict() that is deterministic, row-dependent and counts its calls."""

    def __init__(self) -> None:
        self.frames: list[pd.DataFrame] = []

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        self.frames.append(frame.copy())
        return (
            frame["Prev_SpeedST"].to_numpy() * 1e-3
            + frame["TyreLife"].to_numpy() * 1e-2
            + frame["TrackTemp"].to_numpy() * 1e-4
        )


class StubAgent:
    """The only attribute `_bootstrap_ci` reads off self."""

    def __init__(self, model: RecordingModel) -> None:
        self.model = model


def feature_row(**overrides: float) -> pd.DataFrame:
    return pd.DataFrame([{**BASE_ROW, **overrides}], columns=list(COLUMNS))


def bootstrap(model: RecordingModel, frame: pd.DataFrame | None = None, **kwargs: object):
    return PaceAgent._bootstrap_ci(
        StubAgent(model), feature_row() if frame is None else frame, **kwargs
    )


def reference_loop(
    model: RecordingModel,
    frame: pd.DataFrame | None = None,
    n: int = 200,
    seed: int = 42,
) -> tuple[float, float]:
    """Run the pre-batch sampling order as a reference."""
    feature_df = feature_row() if frame is None else frame
    rng = np.random.default_rng(seed)
    base = feature_df.values.copy().astype(float)
    col_idx = {c: feature_df.columns.get_loc(c) for c in NOISE_COLS}
    preds = []
    for _ in range(n):
        row = base.copy()
        for _col, idx in col_idx.items():
            sigma = abs(base[0, idx]) * _NOISE_PCT
            row[0, idx] += rng.normal(0, sigma)
        df_row = pd.DataFrame(row, columns=feature_df.columns)
        preds.append(float(df_row["Prev_LapTime"].iloc[0]) + float(model.predict(df_row)[0]))
    return float(np.percentile(preds, 10)), float(np.percentile(preds, 90))


def test_the_batch_reproduces_the_loop_exactly() -> None:
    """Bit-identical, not approximately equal."""
    assert bootstrap(RecordingModel()) == reference_loop(RecordingModel())


def test_the_percentiles_are_pinned() -> None:
    """So a rewrite of both sides at once cannot agree its way past the test."""
    assert bootstrap(RecordingModel()) == (GOLDEN_P10, GOLDEN_P90)


def test_the_model_is_called_once() -> None:
    """Send the complete 200-row training-ordered frame in one call."""
    model = RecordingModel()
    bootstrap(model)
    assert len(model.frames) == 1
    (samples,) = model.frames
    assert len(samples) == 200
    assert list(samples.columns) == list(COLUMNS)
    assert (samples["Stint"].to_numpy() == BASE_ROW["Stint"]).all()


def test_n_is_honoured() -> None:
    """A hardcoded 200 inside the batch would pass every test above."""
    model = RecordingModel()
    bootstrap(model, n=37)
    assert len(model.frames[0]) == 37


@pytest.fixture(scope="module")
def default_samples():
    model = RecordingModel()
    bootstrap(model)
    return model.frames[0]


@pytest.mark.parametrize("column", NOISE_COLS)
def test_each_noise_column_actually_moves(default_samples, column: str) -> None:
    """Detect a narrower interval caused by dropping a noise column."""
    assert default_samples[column].nunique() > 1


def test_a_zero_valued_feature_still_consumes_its_draw() -> None:
    """Keep the RNG position when a column has zero variance."""
    zeroed = feature_row(AirTemp=0.0)
    model = RecordingModel()
    assert bootstrap(model, zeroed) == reference_loop(RecordingModel(), zeroed)
    assert (model.frames[0]["AirTemp"].to_numpy() == 0.0).all()


def test_the_seed_decides_the_answer() -> None:
    """Reproducibility, and that the seed argument is still wired through."""
    seed_one = bootstrap(RecordingModel(), seed=1)
    assert seed_one == bootstrap(RecordingModel(), seed=1)
    assert seed_one != bootstrap(RecordingModel(), seed=2)
