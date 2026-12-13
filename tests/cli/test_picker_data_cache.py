"""Verify picker data caches follow the current on-disk race data."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd

from scripts.cli import pickers


def _write_laps(
    raw_dir: Path,
    gp_name: str,
    *,
    driver: str,
    team: str,
    lap: int,
    complete: bool = True,
) -> None:
    race_dir = raw_dir / gp_name
    race_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "Driver": driver,
                "Team": team,
                "LapNumber": lap,
                "LapTime": pd.Timedelta(seconds=90) if complete else pd.NaT,
                "Position": 1,
                "TyreLife": 2,
            }
        ]
    ).to_parquet(race_dir / "laps.parquet", index=False)


def test_missing_or_empty_data_can_be_repaired_at_the_same_path(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pickers, "_DRIVER_DATA_CACHE", {})
    raw_dir = tmp_path / "raw"

    assert pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir) is None
    _write_laps(raw_dir, "Melbourne", driver="NOR", team="McLaren", lap=5, complete=False)
    assert pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir) is None

    _write_laps(raw_dir, "Melbourne", driver="NOR", team="McLaren", lap=5)
    assert pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir) == {
        "NOR": ("McLaren", frozenset({5}))
    }


def test_changed_successful_file_invalidates_only_that_cache_entry(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pickers, "_DRIVER_DATA_CACHE", {})
    raw_dir = tmp_path / "raw"
    _write_laps(raw_dir, "Melbourne", driver="NOR", team="McLaren", lap=5)
    first = pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir)
    assert first == {"NOR": ("McLaren", frozenset({5}))}
    assert pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir) is first

    _write_laps(raw_dir, "Suzuka", driver="VER", team="Red Bull", lap=8)
    assert pickers._load_driver_data(tmp_path, "Suzuka", raw_dir=raw_dir) == {
        "VER": ("Red Bull", frozenset({8}))
    }
    _write_laps(raw_dir, "Melbourne", driver="PIA", team="McLaren", lap=9)
    assert pickers._load_driver_data(tmp_path, "Melbourne", raw_dir=raw_dir) == {
        "PIA": ("McLaren", frozenset({9}))
    }


def test_f1_cli_and_f1_sim_import_one_picker_module() -> None:
    root = Path(__file__).resolve().parents[2]
    code = (
        "import sys; import scripts.f1_cli; import scripts.f1_sim; "
        "import scripts.cli.pickers as pickers; "
        "assert scripts.f1_cli.run_single.__globals__['_load_driver_data'] "
        "is pickers._load_driver_data; "
        "assert 'cli.pickers' not in sys.modules; "
        "assert 'cli.theme' not in sys.modules"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
