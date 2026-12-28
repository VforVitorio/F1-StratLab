"""A cached session is named after the race it holds (#1119).

`SessionLoader.load` fetches by `(year, round_)` and used to name its pickle
after `gp_name`, so the file name and the data inside it came from different
inputs. `data.py:86` documents the path where those two disagree: when
`data/tire_compounds_by_race.json` is missing or lacks the year, `get_gp_names`
falls back to a hardcoded 2024 table, and 2025 round 3 comes back as an
Australian label when the race is Suzuka. The pickle was then written under the
wrong name, and the cache hit checked only `version`, so every later load of
that name returned the wrong race and logged nothing about it.

It happened on this machine: `Melbourne_2025_race.pkl` held Suzuka, 53 laps, and
every measurement taken through it during the design pass was recorded against
the wrong race name.

A year and a round cannot disagree with the session they fetch, so that is what
the file is named after now.
"""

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


def test_the_name_is_built_from_what_decides_the_contents(loader: SessionLoader) -> None:
    """Year and round, the two arguments FastF1 is actually given."""
    path = loader._cache_path(2025, 3)
    assert path.name == "2025_r03_race.pkl"


@pytest.mark.parametrize(("year", "round_"), [(2025, 1), (2025, 3), (2024, 24), (2023, 22)])
def test_a_different_race_is_a_different_file(
    loader: SessionLoader, year: int, round_: int
) -> None:
    """No two rounds may share a path, or one would serve the other."""
    others = [
        loader._cache_path(y, r)
        for y in (2023, 2024, 2025)
        for r in (1, 3, 22, 24)
        if (y, r) != (year, round_)
    ]
    assert loader._cache_path(year, round_) not in others


def test_the_round_is_zero_padded(loader: SessionLoader) -> None:
    """So a directory listing sorts by round rather than lexically.

    Cosmetic on its own, and the reason it is asserted is that changing it later
    would silently orphan every cache a user already has.
    """
    assert loader._cache_path(2025, 3).name < loader._cache_path(2025, 22).name


def test_the_name_carries_no_label_at_all(loader: SessionLoader) -> None:
    """A name holding a label could disagree with the data again.

    This is what makes the fix structural rather than a validation that has to
    be remembered: there is no field in the name for a wrong answer to sit in.
    """
    name = loader._cache_path(2025, 3).name
    for label in ("Melbourne", "Suzuka", "Australia", "Japan"):
        assert label.lower() not in name.lower()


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
