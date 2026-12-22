"""Verify picker data caches follow the current on-disk race data."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from scripts.cli import pickers


@pytest.mark.parametrize("installed", [False, True], ids=["checkout", "installed"])
def test_empty_cache_offers_all_2025_rounds(monkeypatch, tmp_path: Path, installed: bool) -> None:
    from src.arcade import config

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    if installed:
        monkeypatch.setattr(config, "_GP_NAMES_JSON_PATH", tmp_path / "absent.json")
        monkeypatch.setattr(config, "_gp_names_cache", {})

    assert pickers.discover_races(tmp_path) == [
        "Melbourne",
        "Shanghai",
        "Suzuka",
        "Sakhir",
        "Jeddah",
        "Miami_Gardens",
        "Imola",
        "Monaco",
        "Barcelona",
        "Montréal",
        "Spielberg",
        "Silverstone",
        "Spa-Francorchamps",
        "Budapest",
        "Zandvoort",
        "Monza",
        "Baku",
        "Marina_Bay",
        "Austin",
        "Mexico_City",
        "São_Paulo",
        "Las_Vegas",
        "Lusail",
        "Yas_Island",
    ]


@pytest.mark.parametrize("subcommand", ["run_single", "run_h2h"])
def test_selecting_round_prepares_driver_menu_and_reuses_cache(
    monkeypatch, tmp_path: Path, subcommand: str, capsys
) -> None:
    import huggingface_hub

    from scripts.cli import runner
    from src.f1_strat_manager import data_cache

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    raw_dir = tmp_path / "raw" / "2025"
    gp_name = "Yas_Island"

    def download(*, local_dir, allow_patterns, **kwargs):
        assert [p for p in allow_patterns if p.startswith("data/raw/")] == [
            "data/raw/2025/Yas_Island/**"
        ]
        assert not raw_dir.exists()
        staged_root = Path(local_dir) / "data"
        staged_raw_dir = staged_root / "raw" / "2025"
        _write_laps(staged_raw_dir, gp_name, driver="NOR", team="McLaren", lap=5)
        (staged_raw_dir / gp_name / "metadata.json").write_text('{"year": 2025}', encoding="utf-8")
        for asset in data_cache._missing_strategy_assets(tmp_path, 2025):
            staged_asset = staged_root / asset.relative_to(tmp_path)
            staged_asset.parent.mkdir(parents=True, exist_ok=True)
            staged_asset.touch()

    def choose(title, options):
        if title == "Available races (2025):":
            return options.index(gp_name)
        assert gp_name in title
        assert options == ["NOR  ·  McLaren"]
        raise KeyboardInterrupt

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)
    monkeypatch.setattr(pickers, "_arrow_pick", choose)
    launch = getattr(runner, subcommand)
    races = pickers.discover_races(tmp_path)
    assert not raw_dir.exists()

    with pytest.raises(KeyboardInterrupt):
        launch(races, tmp_path, tmp_path / "scripts", None)

    output = capsys.readouterr().out
    assert "Preparing Yas_Island 2025" in output
    assert "race data" in output and "featured laps" in output
    assert [path.name for path in raw_dir.iterdir()] == [gp_name]

    def unexpected_download(*_args, **_kwargs):
        pytest.fail("warm driver selection attempted to download")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", unexpected_download)
    with pytest.raises(KeyboardInterrupt):
        launch(races, tmp_path, tmp_path / "scripts", None)
    assert "Preparing Yas_Island" not in capsys.readouterr().out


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
