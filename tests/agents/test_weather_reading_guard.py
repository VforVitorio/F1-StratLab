"""Fall back on missing weather while preserving real readings, including zero."""

from __future__ import annotations

import pytest

from src.agents._shared_defaults import reading_or_default

# The dict the backend producer really emits for a 2025 lap, verified over real HTTP
# (documents/audits/gates/qatar-lap7-cross-surface.md, Task 2).
PRODUCER_WEATHER_2025 = {
    "air_temp": None,
    "track_temp": None,
    "track_temp_start": None,
    "humidity": None,
    "rainfall": 0,
}


def test_absent_key_also_falls_back():
    assert reading_or_default({}, "track_temp", 38.0) == 38.0


@pytest.mark.parametrize("value", [0.0, 0, False])
def test_a_legitimate_falsy_reading_survives(value):
    """Not an ``or`` fallback: a real 0.0 is a measurement, not an absence."""
    reading = reading_or_default({"track_temp": value}, "track_temp", 38.0)
    assert reading == value
    assert type(reading) is type(value)


def test_a_real_reading_passes_through():
    assert reading_or_default({"air_temp": 23.4}, "air_temp", 28.0) == 23.4


def test_the_producer_shape_never_reaches_float_as_none():
    """float() over every weather key of a real producer payload must not raise."""
    for key, default in (("air_temp", 28.0), ("track_temp", 38.0), ("humidity", 50.0)):
        assert float(reading_or_default(PRODUCER_WEATHER_2025, key, default)) == default, key
