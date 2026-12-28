"""A replay cache slot is keyed by season and round, even when the display label lies."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import pandas as pd
import pytest

from src.arcade import config, data
from src.arcade.data import SessionData, SessionLoader


@pytest.fixture
def loader(tmp_path: Path) -> SessionLoader:
    return SessionLoader(cache_dir=tmp_path)


@pytest.mark.parametrize(
    ("year", "round_", "filename"),
    [
        (2025, 1, "2025_r01_race.pkl"),
        (2025, 3, "2025_r03_race.pkl"),
        (2024, 3, "2024_r03_race.pkl"),
        (2024, 24, "2024_r24_race.pkl"),
        (2023, 22, "2023_r22_race.pkl"),
    ],
)
def test_cache_filename_identifies_year_and_round(loader, year, round_, filename):
    assert loader._cache_path(year, round_) == loader.cache_dir / filename


@pytest.fixture
def local_calendar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide round/location evidence without a checkout data dependency."""
    calendar = {"2025": {"Melbourne": {}, "Shanghai": {}, "Suzuka": {}}}
    path = tmp_path / "tire_compounds_by_race.json"
    path.write_text(json.dumps(calendar), encoding="utf-8")
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(config, "_GP_NAMES_JSON_PATH", path)
    monkeypatch.setattr(config, "_gp_names_cache", {})


@pytest.fixture
def no_calendar_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the same calendar inputs as an installed wheel without local data."""
    missing = tmp_path / "tire_compounds_by_race.json"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(data, "_GP_NAMES_JSON_PATH", missing, raising=False)
    monkeypatch.setattr(config, "_GP_NAMES_JSON_PATH", missing)
    monkeypatch.setattr(config, "_gp_names_cache", {})


@pytest.mark.usefixtures("no_calendar_json")
def test_swapped_legacy_replay_is_rejected_without_calendar_json(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = SessionData(year=2025, gp_name="Australia", location="Melbourne")
    vars(source).pop("round_number", None)
    path = loader._cache_path(2025, 3)
    original = pickle.dumps(source)
    path.write_bytes(original)
    preparation_error = RuntimeError("offline race inputs are unavailable")

    def fail_preparation() -> None:
        raise preparation_error

    monkeypatch.setattr(data, "_enable_fastf1_cache", fail_preparation)
    with pytest.raises(RuntimeError) as caught:
        loader.load(2025, 3, "Australia")

    assert caught.value is preparation_error
    assert path.read_bytes() == original


@pytest.mark.usefixtures("no_calendar_json")
def test_matching_legacy_replay_is_reused_without_calendar_json(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch
) -> None:
    windows = {"NOR": [(100.0, 200.0, "MEDIUM")]}
    source = SessionData(year=2025, gp_name="Japan", location="Suzuka", compound_windows=windows)
    vars(source).pop("round_number", None)
    path = loader._cache_path(2025, 3)
    original = pickle.dumps(source)
    path.write_bytes(original)

    def forbid_preparation() -> None:
        pytest.fail("A valid legacy hit tried to prepare FastF1")

    monkeypatch.setattr(data, "_enable_fastf1_cache", forbid_preparation)
    loaded = loader.load(2025, 3, "Australia")

    assert loaded.location == source.location
    assert loaded.compound_windows == windows
    assert path.read_bytes() == original


@pytest.mark.usefixtures("no_calendar_json")
def test_refresh_bypasses_the_pickle_and_preserves_a_legacy_replay_on_failure(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch
) -> None:
    windows = {"NOR": [(100.0, 135.0, "MEDIUM")]}
    source = SessionData(year=2025, location="Suzuka", compound_windows=windows)
    vars(source).pop("round_number", None)
    path = loader._cache_path(2025, 3)
    original = pickle.dumps(source)
    path.write_bytes(original)
    failure = ConnectionError("FastF1 is unavailable")

    def forbid_read(*args: object) -> None:
        pytest.fail("A refresh tried to read the old pickle")

    def fail_source(year: int, round_: int, session: str) -> None:
        assert (year, round_, session) == (2025, 3, "R")
        assert path.read_bytes() == original
        raise failure

    monkeypatch.setattr(data, "_enable_fastf1_cache", lambda: None)
    monkeypatch.setattr(data.fastf1, "get_session", fail_source)
    with monkeypatch.context() as refresh_only:
        refresh_only.setattr(loader, "_read_cache", forbid_read)
        with pytest.raises(ConnectionError) as caught:
            loader.load(2025, 3, "Japan", refresh=True)

    assert caught.value is failure
    assert path.read_bytes() == original
    assert loader.load(2025, 3, "Japan").compound_windows == windows


def _write_cache(loader: SessionLoader, session: SessionData) -> Path:
    """Write the payload into the requested Melbourne slot."""
    path = loader._cache_path(2025, 1)
    path.write_bytes(pickle.dumps(session))
    return path


@pytest.mark.parametrize("with_windows", [False, True])
@pytest.mark.usefixtures("local_calendar")
def test_legacy_hit_keeps_payload_and_ignores_display_label(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch, with_windows: bool
) -> None:
    windows = {"NOR": [(100.0, 200.0, "MEDIUM")]} if with_windows else {}
    source = SessionData(
        year=2025, gp_name="Australia", location="Melbourne", compound_windows=windows
    )
    vars(source).pop("round_number", None)
    path = _write_cache(loader, source)
    original = path.read_bytes()

    def forbid_preparation() -> None:
        pytest.fail("A valid legacy hit tried to prepare FastF1")

    monkeypatch.setattr(data, "_enable_fastf1_cache", forbid_preparation)
    loaded = loader.load(2025, 1, "Unrelated display label")

    assert loaded.location == "Melbourne"
    assert loaded.compound_windows == windows
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "defect",
    [
        "wrong-year",
        "wrong-location",
        "wrong-round",
        "wrong-version",
        "no-version",
        "no-windows",
        "corrupt",
    ],
)
@pytest.mark.usefixtures("local_calendar")
def test_invalid_cache_surfaces_original_preparation_error(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch, defect: str
) -> None:
    source = SessionData(year=2025, gp_name="Melbourne", location="Melbourne")
    vars(source).pop("round_number", None)
    if defect == "wrong-year":
        source.year = 2024
    elif defect == "wrong-location":
        source.location = "Suzuka"
    elif defect == "wrong-round":
        source.round_number = 3
    elif defect == "wrong-version":
        source.version = "v18"
    elif defect == "no-version":
        del source.version
    elif defect == "no-windows":
        del source.compound_windows
    path = _write_cache(loader, source)
    if defect == "corrupt":
        path.write_bytes(b"truncated pickle")
    original = path.read_bytes()
    preparation_error = RuntimeError("offline race inputs are unavailable")

    def fail_preparation() -> None:
        raise preparation_error

    monkeypatch.setattr(data, "_enable_fastf1_cache", fail_preparation)
    with pytest.raises(RuntimeError) as caught:
        loader.load(2025, 1, "Melbourne")

    assert caught.value is preparation_error
    assert path.read_bytes() == original


@pytest.mark.parametrize("generated", [True, False], ids=["known-generated-lap", "no-proof"])
@pytest.mark.usefixtures("local_calendar")
def test_shortened_window_requires_independent_generated_lap_evidence(
    loader: SessionLoader, monkeypatch: pytest.MonkeyPatch, generated: bool
) -> None:
    race_folder = loader.cache_dir / "raw/2025/Melbourne"
    race_folder.mkdir(parents=True)
    pd.DataFrame(
        {
            "Driver": ["NOR", "NOR"],
            "LapStartTime": pd.to_timedelta([50, 100], unit="s"),
            "Time": pd.to_timedelta([95, 250], unit="s"),
            "Compound": ["SOFT", "MEDIUM"],
            "FastF1Generated": [False, generated],
        }
    ).to_parquet(race_folder / "laps.parquet")
    windows = {"NOR": [(50.0, 95.0, "SOFT"), (100.0, 135.0, "MEDIUM")]}
    source = SessionData(year=2025, location="Melbourne", compound_windows=windows)
    vars(source).pop("round_number", None)
    path = _write_cache(loader, source)
    original = path.read_bytes()
    preparation_error = RuntimeError("offline race inputs are unavailable")

    def fail_preparation() -> None:
        raise preparation_error

    monkeypatch.setattr(data, "_enable_fastf1_cache", fail_preparation)
    if generated:
        with pytest.raises(RuntimeError) as caught:
            loader.load(2025, 1, "Melbourne")
        assert caught.value is preparation_error
    else:
        assert loader.load(2025, 1, "Melbourne").compound_windows == windows

    assert path.read_bytes() == original
