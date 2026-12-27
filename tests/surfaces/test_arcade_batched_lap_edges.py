"""Replay lap edges through the extraction and resampling paths."""

from dataclasses import fields
from types import SimpleNamespace

import fastf1
import numpy as np
import pandas as pd
import pytest
from fastf1.core import Laps, Telemetry

from src.arcade import data

pytestmark = pytest.mark.skipif(
    fastf1.__version__ != "3.9.2",
    reason="The batched path and its FastF1 reference are specific to 3.9.2",
)


def _telemetry(times=(0, 0.5, 1.5, 2, 2.5, 3)):
    origin = pd.Timestamp("2025-01-01")
    clock = pd.to_timedelta(times, unit="s")
    seconds = clock.total_seconds().to_numpy()
    return Telemetry(
        {
            "Date": origin + clock,
            "Time": clock,
            "SessionTime": clock,
            "X": 10 * seconds,
            "Y": seconds**2,
            "nGear": np.arange(1, len(clock) + 1),
            "Distance": 30 * seconds,
        },
        session=SimpleNamespace(t0_date=origin),
        driver="1",
    )


def _laps(starts=(0, 1.125, 2.25), ends=(1.125, 1.875, 3)):
    return Laps(
        {
            "Driver": ["SYN"] * 3,
            "DriverNumber": ["1"] * 3,
            "LapNumber": [1, 2, 3],
            "Compound": ["SOFT", "HARD", "MEDIUM"],
            "TyreLife": [1.0, 9.0, 2.0],
            "LapStartTime": pd.to_timedelta(starts, unit="s"),
            "Time": pd.to_timedelta(ends, unit="s"),
        }
    )


@pytest.fixture
def legacy_laps(monkeypatch):
    seen = []
    slice_by_lap = Telemetry.slice_by_lap

    def observe(telemetry, lap, *args, **kwargs):
        seen.append(lap.LapNumber)
        return slice_by_lap(telemetry, lap, *args, **kwargs)

    monkeypatch.setattr(Telemetry, "slice_by_lap", observe)
    return seen


def _extract(monkeypatch, telemetry, laps):
    with monkeypatch.context() as patch:
        patch.setattr(data, "_enable_fastf1_cache", lambda: None)
        patch.setattr(data, "_merge_driver_channels", lambda _: telemetry)
        return data._process_driver_data(("1", SimpleNamespace(laps=laps), "SYN"))


def _lap_samples(result):
    raw = result["data"]
    return list(zip(raw["t"], raw["lap"], strict=True))


def _assert_same_frames(first, second, frame_count):
    loader = data.SessionLoader()
    timeline, start = loader._build_timeline([first])
    assert len(timeline) == frame_count
    actual = loader._resample_all([first], timeline, start, 100.0)["SYN"]
    expected = loader._resample_all([second], timeline, start, 100.0)["SYN"]
    for channel in fields(actual):
        left, right = getattr(actual, channel.name), getattr(expected, channel.name)
        assert (left.dtype, left.shape, left.tobytes()) == (
            right.dtype,
            right.shape,
            right.tobytes(),
        ), channel.name


def test_batch_preserves_shared_boundaries_and_original_samples_across_a_gap(
    monkeypatch, legacy_laps
):
    telemetry, laps = _telemetry(), _laps()
    batched = _extract(monkeypatch, telemetry, laps)
    assert _lap_samples(batched) == [
        (0, 1),
        (0.5, 1),
        (1.125, 1),
        (1.125, 2),
        (1.5, 2),
        (1.875, 2),
        (2.25, 3),
        (2.5, 3),
        (3, 3),
    ]
    raw = batched["data"]
    zeros = np.zeros_like(raw["t"])
    for channel in ("speed", "drs", "throttle", "brake"):
        np.testing.assert_array_equal(raw[channel], zeros, err_msg=channel)
    assert not legacy_laps

    with monkeypatch.context() as patch:
        patch.setattr(data, "_batch_lap_windows", lambda *_: None)
        per_lap = _extract(monkeypatch, telemetry, laps)
    assert batched["data"].keys() == per_lap["data"].keys()
    for name, actual in batched["data"].items():
        expected = per_lap["data"][name]
        assert (actual.dtype, actual.shape, actual.tobytes()) == (
            expected.dtype,
            expected.shape,
            expected.tobytes(),
        ), name
    _assert_same_frames(batched, per_lap, 75)


@pytest.mark.parametrize(
    ("lap_column", "milliseconds"),
    [
        pytest.param("Time", [1125, 18446744075585, 3000], id="end-time-ms"),
        pytest.param("LapStartTime", [0, 18446744074835, 2250], id="start-time-ms"),
    ],
)
def test_mixed_resolution_lap_bounds_skip_the_invalid_lap(
    monkeypatch, legacy_laps, lap_column, milliseconds
):
    laps = _laps()
    laps[lap_column] = np.array(milliseconds, dtype="timedelta64[ms]")

    result = _extract(monkeypatch, _telemetry(), laps)

    assert legacy_laps == [1, 2, 3]
    assert _lap_samples(result) == [
        (0, 1),
        (0.5, 1),
        (1.125, 1),
        (2.25, 3),
        (2.5, 3),
        (3, 3),
    ]


def test_missing_required_y_raises_key_error(monkeypatch, legacy_laps):
    telemetry = _telemetry().drop(columns="Y")
    with pytest.raises(KeyError, match="^'Y'$"):
        _extract(monkeypatch, telemetry, _laps())
    assert not legacy_laps


def test_zero_width_lap_keeps_both_raw_boundary_rows(monkeypatch, legacy_laps):
    telemetry = _telemetry((0, 0.5, 1.5, 2))
    laps = _laps(starts=(0, 1.125, 1.125), ends=(1.125, 1.125, 2))
    kept = _extract(monkeypatch, telemetry, laps)
    assert _lap_samples(kept) == [
        (0, 1),
        (0.5, 1),
        (1.125, 1),
        (1.125, 2),
        (1.125, 2),
        (1.125, 3),
        (1.5, 3),
        (2, 3),
    ]
    raw = kept["data"]
    assert raw["tyre_life"][raw["lap"] == 2].tolist() == [9.0, 9.0]
    assert legacy_laps == [1, 2, 3]

    without_zero_width = _extract(monkeypatch, telemetry, laps.drop(index=1))
    _assert_same_frames(kept, without_zero_width, 50)


def test_overlap_duplicate_times_and_nat_keep_the_per_lap_behavior(monkeypatch, legacy_laps):
    overlap = _extract(monkeypatch, _telemetry(), _laps(starts=(0, 0.875, 2.25)))
    shared_window = [(t, lap) for t, lap in _lap_samples(overlap) if 0.875 <= t <= 1.125]
    assert shared_window == [(0.875, 2), (1.125, 1)]
    assert legacy_laps == [1, 2, 3]

    legacy_laps.clear()
    duplicate_times = _telemetry((0, 0.5, 1.5, 1.5, 2, 2.5, 3))
    assert _extract(monkeypatch, duplicate_times, _laps()) is None
    assert legacy_laps == [1, 2, 3]

    legacy_laps.clear()
    with pytest.raises(NotImplementedError, match="NaNs in the index"):
        _extract(monkeypatch, _telemetry(), _laps(starts=(0, np.nan, 2.25)))
    assert legacy_laps == [1, 2]
