"""Regression tests for race-scoped CLI selections and lap validation."""

import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest

from scripts import f1_cli, f1_sim
from scripts.cli import pickers


def test_driver_and_rival_pickers_use_the_selected_race(tmp_path, monkeypatch):
    parquet = tmp_path / "laps.parquet"
    parquet.touch()
    frame = pd.DataFrame(
        [
            {
                "Driver": "DOO",
                "Team": "Alpine",
                "LapNumber": 1,
                "LapTime": None,
                "Position": None,
                "TyreLife": 1,
            },
            {
                "Driver": "NOR",
                "Team": "McLaren",
                "LapNumber": 3,
                "LapTime": 90.0,
                "Position": 1,
                "TyreLife": 3,
            },
            {
                "Driver": "PIA",
                "Team": "McLaren",
                "LapNumber": 5,
                "LapTime": 91.0,
                "Position": 2,
                "TyreLife": 5,
            },
        ]
    )
    monkeypatch.setattr(pickers, "_resolve_raw_laps_path", lambda *_args: parquet)
    monkeypatch.setattr(pd, "read_parquet", lambda *_args, **_kwargs: frame.copy())
    selections = []

    def choose(_title, options):
        selections.append(options)
        return 1 if len(selections) == 1 else 0

    monkeypatch.setattr(pickers, "_arrow_pick", choose)

    assert pickers.pick_driver("Driver", tmp_path, "Miami_Gardens") == ("PIA", "McLaren")
    assert "DOO" not in pickers._load_driver_data(tmp_path, "Miami_Gardens")
    assert pickers.pick_rival_code(tmp_path, "Miami_Gardens", "PIA") == "NOR"
    assert selections == [
        ["NOR  ·  McLaren", "PIA  ·  McLaren"],
        ["NOR  ·  McLaren"],
    ]


def test_lap_bound_comes_from_raw_race_data(tmp_path, monkeypatch):
    race_dir = tmp_path / "raw" / "2025" / "Suzuka"
    race_dir.mkdir(parents=True)
    (race_dir / "laps.parquet").touch()
    raw_laps = pd.DataFrame(
        [
            {
                "Driver": "NOR",
                "Team": "McLaren",
                "LapNumber": 52,
                "LapTime": 92.0,
                "Position": 3,
                "TyreLife": 7,
            },
            {
                "Driver": "NOR",
                "Team": "McLaren",
                "LapNumber": 53,
                "LapTime": 93.0,
                "Position": 3,
                "TyreLife": 8,
            },
            {
                "Driver": "NOR",
                "Team": "McLaren",
                "LapNumber": 54,
                "LapTime": None,
                "Position": None,
                "TyreLife": 9,
            },
            {
                "Driver": "VER",
                "Team": "Red Bull",
                "LapNumber": 53,
                "LapTime": 91.0,
                "Position": 1,
                "TyreLife": 8,
            },
        ]
    )
    parquet_reads = []
    monkeypatch.setattr(
        pd,
        "read_parquet",
        lambda path, columns: parquet_reads.append((path, columns)) or raw_laps.copy(),
    )

    drivers = pickers._load_driver_data(tmp_path, "Suzuka", raw_dir=race_dir.parent)

    assert max(drivers["NOR"][1]) == 53
    assert max(drivers["VER"][1]) == 53
    assert drivers["NOR"][1] == frozenset({52, 53})
    assert "ZZZ" not in drivers
    assert "NOR" in drivers
    assert parquet_reads[0][0] == race_dir / "laps.parquet"


def test_pick_laps_reprompts_for_malformed_reversed_and_out_of_range_values(monkeypatch, capsys):
    answers = iter(["oops", "40-15", "9-11", "9" * 4301, "8-9", "5-7"])
    monkeypatch.setattr(pickers.Prompt, "ask", lambda *_args, **_kwargs: next(answers))

    assert pickers.pick_laps(max_lap=10, valid_laps=frozenset({1, 3, 5, 7, 10})) == "5-7"
    output = capsys.readouterr().out
    assert "positive lap" in output
    assert "greater than or equal" in output
    assert "ends at lap 10" in output
    assert "too large" in output
    assert "no complete lap" in output


@pytest.mark.parametrize(("answer", "expected"), [("7", "7"), ("all", None), ("", None)])
def test_pick_laps_accepts_single_lap_and_all(answer, expected, monkeypatch):
    monkeypatch.setattr(pickers.Prompt, "ask", lambda *_args, **_kwargs: answer)

    assert pickers.pick_laps(max_lap=10) == expected


def test_f1_strat_version_exits_before_the_wizard(monkeypatch, capsys):
    monkeypatch.setattr(f1_cli, "_run_wizard", lambda: pytest.fail("wizard started"))
    monkeypatch.setattr("sys.argv", ["f1-strat", "--version"])

    with pytest.raises(SystemExit) as exc:
        f1_cli.main()

    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("f1-strat ")


def test_f1_strat_rejects_unknown_arguments_before_the_wizard(monkeypatch, capsys):
    monkeypatch.setattr(f1_cli, "_run_wizard", lambda: pytest.fail("wizard started"))
    monkeypatch.setattr("sys.argv", ["f1-strat", "--not-a-menu-option"])

    with pytest.raises(SystemExit) as exc:
        f1_cli.main()

    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_f1_sim_version_and_bad_laps_exit_before_simulation_import():
    version = subprocess.run(
        [sys.executable, "scripts/f1_sim.py", "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    help_output = subprocess.run(
        [sys.executable, "scripts/f1_sim.py", "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    malformed = subprocess.run(
        [sys.executable, "scripts/f1_sim.py", "Melbourne", "NOR", "McLaren", "--laps", "oops"],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert version.returncode == 0
    assert version.stdout.startswith("f1-sim ")
    assert help_output.returncode == 0
    assert "--no-llm" in help_output.stdout
    assert "--interval SECONDS" in help_output.stdout
    assert "--radio-every N" in help_output.stdout
    assert "f1-sim Sakhir NOR McLaren --laps 15-25" in help_output.stdout
    assert malformed.returncode == 2
    assert "--laps must be a positive lap number" in malformed.stderr
    assert "Traceback" not in malformed.stderr


def test_f1_sim_rejects_lap_numbers_beyond_python_integer_limit():
    parser = f1_sim.argparse.ArgumentParser(prog="f1-sim")

    with pytest.raises(SystemExit) as exc:
        f1_sim._parse_laps("9" * 4301, parser)

    assert exc.value.code == 2


@pytest.mark.parametrize("year", [2023, 2024, 2026, 2030])
@pytest.mark.parametrize("no_llm", [False, True])
def test_f1_sim_rejects_unsupported_year_before_loading_data_or_runner(
    monkeypatch, capsys, year, no_llm
):
    argv = ["f1-sim", "Melbourne", "NOR", "McLaren", "--year", str(year)]
    if no_llm:
        argv.append("--no-llm")
    monkeypatch.setattr("sys.argv", argv)

    # Fail on import so neither dependency can load data or initialize the simulation.
    monkeypatch.setitem(sys.modules, "scripts.cli.pickers", None)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert f"f1-sim: error: unsupported season {year}" in error
    assert "Strategy CLI inference supports 2025 only" in error


@pytest.mark.parametrize(
    "gp_name", ["../2024/Barcelona", r"..\2024\Barcelona", "..", "C:Barcelona"]
)
def test_f1_sim_rejects_gp_paths_before_loading_data(monkeypatch, capsys, gp_name):
    monkeypatch.setattr("sys.argv", ["f1-sim", gp_name, "NOR", "McLaren", "--year", "2025"])
    monkeypatch.setitem(sys.modules, "scripts.cli.pickers", None)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert "Grand Prix must be a single folder name" in capsys.readouterr().err


@pytest.fixture
def strategy_input_paths(tmp_path, monkeypatch):
    raw_dir = tmp_path / "custom raw"
    race_dir = raw_dir / "Barcelona"
    race_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "Driver": ["NOR"],
            "Team": ["McLaren"],
            "LapNumber": [1],
            "LapTime": [pd.Timedelta(seconds=91)],
            "Position": [1],
            "TyreLife": [1],
        }
    ).to_parquet(race_dir / "laps.parquet")
    featured = tmp_path / "laps_featured_2025.parquet"
    monkeypatch.setattr(
        "sys.argv",
        [
            "f1-sim",
            "Barcelona",
            "nor",
            "mclaren",
            "--raw-dir",
            str(raw_dir),
            "--featured",
            str(featured),
            "--no-first-run",
            "--no-llm",
        ],
    )
    return race_dir / "metadata.json", featured


@pytest.mark.parametrize(
    "raw_year,featured_years,expected_error",
    [
        (2024, [2024], "raw race season 2024"),
        (2024, [2025], "raw race season 2024"),
        (2025, [2024], "featured parquet must contain only Year=2025"),
        (2025, [2025, 2024], "featured parquet must contain only Year=2025"),
    ],
)
def test_f1_sim_rejects_unsupported_data_seasons(
    monkeypatch, capsys, strategy_input_paths, raw_year, featured_years, expected_error
):
    metadata, featured = strategy_input_paths
    metadata.write_text(f'{{"year": {raw_year}}}', encoding="utf-8")
    pd.DataFrame({"Year": featured_years}).to_parquet(featured)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)
    monkeypatch.setattr("sys.argv", [*sys.argv, "--year", "2025"])

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert expected_error in capsys.readouterr().err


@pytest.mark.parametrize("contents", [None, "invalid JSON", "{}", '{"year": 2025.9}'])
def test_f1_sim_rejects_unverifiable_raw_season(
    monkeypatch, capsys, strategy_input_paths, contents
):
    metadata, featured = strategy_input_paths
    if contents is not None:
        metadata.write_text(contents, encoding="utf-8")
    pd.DataFrame({"Year": [2025]}).to_parquet(featured)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "cannot verify raw race season" in error
    assert "metadata.json" in error


@pytest.mark.parametrize(
    "contents",
    [None, b"not a parquet", {"Lap": [1]}, {"Year": []}, {"Year": [2025, None]}],
    ids=["missing", "corrupt", "no-year-column", "empty", "null-year"],
)
def test_f1_sim_rejects_unverifiable_featured_season(
    monkeypatch, capsys, strategy_input_paths, contents
):
    metadata, featured = strategy_input_paths
    metadata.write_text('{"year": 2025}', encoding="utf-8")
    if isinstance(contents, bytes):
        featured.write_bytes(contents)
    elif contents is not None:
        pd.DataFrame(contents).to_parquet(featured)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "cannot verify featured parquet season" in error
    assert "Traceback" not in error


def test_delegated_radio_model_is_scoped_to_one_run(monkeypatch, strategy_input_paths):
    from src.f1_strat_manager.data_cache import radio_model

    metadata, featured = strategy_input_paths
    metadata.write_text('{"year": 2025}', encoding="utf-8")
    pd.DataFrame({"Year": [2025]}).to_parquet(featured)
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--whisper-model", "base"])
    models = []
    runner = ModuleType("scripts.run_simulation_cli")
    runner.main = lambda: models.append(radio_model.get())
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", runner)
    f1_sim.main()
    assert models == ["base"]
    assert radio_model.get() == "turbo"


@pytest.mark.parametrize("year_args", [[], ["--year", "2025"]], ids=["default", "explicit"])
def test_f1_sim_preserves_2025_custom_data_paths(monkeypatch, strategy_input_paths, year_args):
    metadata, featured = strategy_input_paths
    metadata.write_text('{"year": 2025}', encoding="utf-8")
    pd.DataFrame({"Year": [2025, 2025]}).to_parquet(featured)
    data_args = sys.argv[4:]
    monkeypatch.setattr("sys.argv", [*sys.argv, *year_args])
    launches = []
    runner = ModuleType("scripts.run_simulation_cli")
    runner.main = lambda: launches.append(sys.argv[1:])
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", runner)

    f1_sim.main()

    assert launches == [["Barcelona", "NOR", "McLaren", *data_args]]


@pytest.mark.parametrize("has_raw_laps", [False, True], ids=["cold", "partial"])
def test_f1_sim_prepares_default_inputs_before_driver_lookup(
    monkeypatch, strategy_input_paths, has_raw_laps
):
    from src.f1_strat_manager import data_cache

    custom_metadata, custom_featured = strategy_input_paths
    data_root = custom_featured.parent / "cache"
    raw_dir = data_root / "raw" / "2025"
    race_dir = raw_dir / "Melbourne"
    featured = data_root / "processed" / "laps_featured_2025.parquet"
    raw_laps = (custom_metadata.parent / "laps.parquet").read_bytes()
    if has_raw_laps:
        race_dir.mkdir(parents=True)
        (race_dir / "laps.parquet").write_bytes(raw_laps)

    def populate_cache(year, gp_name, show_progress=True):
        assert (year, gp_name, show_progress) == (2025, "Melbourne", True)
        race_dir.mkdir(parents=True, exist_ok=True)
        (race_dir / "laps.parquet").write_bytes(raw_laps)
        (race_dir / "metadata.json").write_text('{"year": 2025}', encoding="utf-8")
        featured.parent.mkdir(parents=True)
        pd.DataFrame({"Year": [2025]}).to_parquet(featured)
        return race_dir

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.setattr("sys.argv", ["f1-sim", "Melbourne", "NOR", "McLaren", "--no-llm"])
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.setattr(data_cache, "ensure_strategy_data", populate_cache, raising=False)
    launches = []
    runner = ModuleType("scripts.run_simulation_cli")
    runner.main = lambda: launches.append(sys.argv[1:])
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", runner)

    f1_sim.main()

    assert launches == [
        [
            "Melbourne",
            "NOR",
            "McLaren",
            "--raw-dir",
            str(raw_dir),
            "--featured",
            str(featured),
            "--no-first-run",
            "--no-llm",
        ]
    ]


def test_f1_sim_checks_downloaded_featured_season(monkeypatch, capsys, strategy_input_paths):
    from src.f1_strat_manager import data_cache

    metadata, custom_featured = strategy_input_paths
    data_root = custom_featured.parent / "cache"
    race_dir = data_root / "raw" / "2025" / "Barcelona"
    featured = data_root / "processed" / "laps_featured_2025.parquet"

    def populate_cache(year, gp_name, show_progress=True):
        race_dir.mkdir(parents=True)
        (race_dir / "metadata.json").write_text('{"year": 2025}', encoding="utf-8")
        (race_dir / "laps.parquet").write_bytes(metadata.with_name("laps.parquet").read_bytes())
        featured.parent.mkdir(parents=True)
        pd.DataFrame({"Year": [2024]}).to_parquet(featured)
        return race_dir

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.setattr("sys.argv", [*sys.argv[:4], "--no-llm"])
    monkeypatch.setattr(data_cache, "ensure_strategy_data", populate_cache, raising=False)
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", None)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert "featured parquet must contain only Year=2025" in capsys.readouterr().err


def test_f1_sim_rejects_ranges_outside_driver_data(monkeypatch, capsys):
    parser = f1_sim.argparse.ArgumentParser(prog="f1-sim")
    lap_range = f1_sim._parse_laps("8-11", parser)
    assert lap_range == (8, 11)

    lookups = []

    def load_driver_data(*args):
        lookups.append(args)
        return {"NOR": ("McLaren", frozenset({1, 5, 10}))}

    monkeypatch.setattr(pickers, "_load_driver_data", load_driver_data)
    monkeypatch.setattr(
        "sys.argv",
        [
            "f1-sim",
            "Melbourne",
            "NOR",
            "McLaren",
            "--raw-dir",
            "custom-raw",
            "--featured",
            "custom-featured.parquet",
            "--no-first-run",
            "--laps",
            "8-11",
        ],
    )
    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert lookups[0][3] == Path("custom-raw")
    assert "this driver's data ends at lap 10" in capsys.readouterr().err


def test_f1_sim_rejects_ranges_without_a_complete_lap(monkeypatch, capsys):
    monkeypatch.setattr(
        pickers,
        "_load_driver_data",
        lambda *_args: {"NOR": ("McLaren", frozenset({1, 3, 10}))},
    )
    monkeypatch.setattr(
        "sys.argv",
        ["f1-sim", "Melbourne", "NOR", "McLaren", "--laps", "8-9", "--no-first-run"],
    )

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert "contains no complete lap" in capsys.readouterr().err


def test_f1_sim_normalizes_driver_and_rival_codes_before_delegation():
    args = f1_sim.argparse.Namespace(
        gp_name="Melbourne",
        driver="nor",
        team="McLaren",
        year=2025,
        raw_dir=None,
        featured=None,
        no_first_run=True,
        laps="5",
        no_llm=True,
        provider=None,
        interval=0.0,
        radio_every=0,
        no_real_radios=True,
        whisper_model="turbo",
        rival="ver",
        verbose=False,
    )

    assert f1_sim._runner_arguments(args) == [
        "Melbourne",
        "NOR",
        "McLaren",
        "--no-first-run",
        "--laps",
        "5",
        "--no-llm",
        "--no-real-radios",
        "--rival",
        "VER",
    ]


def test_f1_sim_rejects_driver_missing_from_raw_race(monkeypatch, capsys):
    monkeypatch.setattr(
        pickers,
        "_load_driver_data",
        lambda *_args: {"NOR": ("McLaren", frozenset({1, 57}))},
    )
    monkeypatch.setattr("sys.argv", ["f1-sim", "Miami_Gardens", "ZZZ", "Alpine", "--no-first-run"])

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert "driver ZZZ is not present at Miami_Gardens" in capsys.readouterr().err


@pytest.mark.parametrize(
    "arguments,expected_error",
    [
        (["Silverstone", "BOR", "McLaren", "--laps", "3"], "does not match driver BOR"),
        (
            ["Silverstone", "BOR", "Kick Sauber", "--rival", "ZZZ"],
            "rival ZZZ is not present at Silverstone",
        ),
        (
            ["Silverstone", "BOR", "Kick Sauber", "--rival", ""],
            "the rival code cannot be empty",
        ),
        (
            ["Silverstone", "BOR", "Kick Sauber", "--rival", "bor"],
            "the rival must be a different driver",
        ),
    ],
)
def test_f1_sim_rejects_wrong_team_or_rival_before_runner(
    monkeypatch, capsys, arguments, expected_error
):
    monkeypatch.setattr(
        pickers,
        "_load_driver_data",
        lambda *_args: {
            "BOR": ("Kick Sauber", frozenset({1, 2, 3})),
            "VER": ("Red Bull Racing", frozenset({1, 2, 3})),
        },
    )
    monkeypatch.setattr("sys.argv", ["f1-sim", *arguments, "--no-first-run"])
    runner = ModuleType("scripts.run_simulation_cli")
    runner.main = lambda: pytest.fail("invalid arguments reached the simulation runner")
    monkeypatch.setitem(sys.modules, "scripts.run_simulation_cli", runner)

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    assert expected_error in capsys.readouterr().err


def test_f1_sim_reports_missing_raw_data_without_traceback(monkeypatch, capsys):
    monkeypatch.setattr(pickers, "_load_driver_data", lambda *_args: None)
    monkeypatch.setattr(
        "sys.argv",
        [
            "f1-sim",
            "Melbourne",
            "NOR",
            "McLaren",
            "--raw-dir",
            "missing-raw-root",
            "--no-first-run",
            "--laps",
            "5",
        ],
    )

    with pytest.raises(SystemExit) as exc:
        f1_sim.main()

    assert exc.value.code == 2
    output = capsys.readouterr().err
    assert "cannot read raw lap data for Melbourne" in output
    assert "Traceback" not in output
