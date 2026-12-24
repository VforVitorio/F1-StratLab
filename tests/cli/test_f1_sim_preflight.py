"""Verify the shared strategy CLI preflight against local inputs."""

import builtins
import os
import shutil
import socket
import sys
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest
from dotenv import load_dotenv
from test_menu_input_hardening import strategy_input_paths as strategy_input_paths

from scripts import f1_sim
from scripts.cli import pickers
from scripts.f1_sim import parse_and_validate
from src.f1_strat_manager import chatgpt_credentials, data_cache


def _unexpected_io(*args, **kwargs):
    pytest.fail("preflight attempted real setup or network access")


@pytest.fixture(autouse=True)
def isolate_preflight(monkeypatch):
    original_import = builtins.__import__
    forbidden = (
        "run_simulation_cli",
        "scripts.run_simulation_cli",
        "scripts.cli.simulate",
        "src.agents",
        "src.strategy",
    )

    def checked_import(name, globals=None, locals=None, fromlist=(), level=0):
        names = [name, *(f"{name}.{item}" for item in fromlist or ())]
        for requested in names:
            if any(
                requested == prefix or requested.startswith(prefix + ".") for prefix in forbidden
            ):
                pytest.fail(f"preflight attempted to import {requested}")
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", checked_import)
    monkeypatch.setattr(data_cache, "_snapshot_download", _unexpected_io)
    monkeypatch.setattr(socket.socket, "connect", _unexpected_io)
    monkeypatch.setattr(socket.socket, "connect_ex", _unexpected_io)
    monkeypatch.setattr(socket, "getaddrinfo", _unexpected_io)


@pytest.fixture
def local_args(strategy_input_paths):
    metadata, featured = strategy_input_paths
    metadata.write_text('{"year": 2025}', encoding="utf-8")
    pd.DataFrame({"Year": [2025]}).to_parquet(featured)
    laps = metadata.with_name("laps.parquet")
    nor = pd.read_parquet(laps)
    ver = nor.assign(Driver="VER", Team="Red Bull Racing", Position=2)
    pd.concat([nor, nor.assign(LapNumber=3), ver], ignore_index=True).to_parquet(laps)
    return sys.argv[1:]


@pytest.mark.parametrize(
    "flag,display",
    [("--help", "--no-llm"), ("--version", "strategy-smoke ")],
)
def test_preflight_exits_early_with_help_or_version(flag, display, monkeypatch, capsys):
    monkeypatch.setattr(data_cache, "get_data_root", _unexpected_io)
    with pytest.raises(SystemExit) as exc:
        parse_and_validate([flag], prog="strategy-smoke")
    assert exc.value.code == 0
    assert display in capsys.readouterr().out


@pytest.mark.parametrize("setting", [None, "", "typo"])
def test_headless_rich_launch_requires_provider_before_runner(
    monkeypatch, tmp_path, capsys, local_args, setting
):
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    if setting is None:
        monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("F1_LLM_PROVIDER", setting)

    with pytest.raises(SystemExit) as exc:
        parse_and_validate([arg for arg in local_args if arg != "--no-llm"], interactive=True)

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "F1_LLM_PROVIDER" in error and "--no-llm" in error


def test_fast_profile_is_independent_of_provider_and_offline_wins(monkeypatch, local_args):
    monkeypatch.setenv("F1_STRAT_PROFILE", "rich")
    online = [arg for arg in local_args if arg != "--no-llm"]
    args = parse_and_validate([*online, "--provider", "lmstudio", "--profile", "fast"])
    assert (args.profile, args.provider) == ("fast", "lmstudio")
    offline = parse_and_validate([*local_args, "--profile", "fast"])
    assert (offline.profile, offline.provider) == ("no-llm", None)


def test_invalid_explicit_provider_is_rejected_before_cache_setup(monkeypatch, capsys):
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setattr(f1_sim, "_prepare_strategy_cache", _unexpected_io)

    with pytest.raises(SystemExit) as exc:
        parse_and_validate(["Melbourne", "NOR", "McLaren", "--provider", "typo"])

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "--provider must be openai, lmstudio or chatgpt" in error


@pytest.mark.parametrize(
    ("connection_id", "model", "diagnostic"),
    [
        (None, None, "Run f1-chatgpt to select an account and model"),
        ("a" * 64, None, "both F1_CHATGPT_CONNECTION_ID and F1_CHATGPT_MODEL"),
        ("bad-id", "synthetic-model", "F1_CHATGPT_CONNECTION_ID"),
        ("a" * 64, "invalid/model", "F1_CHATGPT_MODEL"),
    ],
)
def test_chatgpt_rejects_bad_selection_before_cache_setup(
    monkeypatch, tmp_path, capsys, connection_id, model, diagnostic
):
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(f1_sim, "_prepare_strategy_cache", _unexpected_io)
    monkeypatch.setattr(
        chatgpt_credentials, "CredentialStore", lambda: SimpleNamespace(selection=lambda: None)
    )
    for key, value in (("F1_CHATGPT_CONNECTION_ID", connection_id), ("F1_CHATGPT_MODEL", model)):
        monkeypatch.delenv(key, raising=False)
        if value is not None:
            monkeypatch.setenv(key, value)
    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")

    with pytest.raises(SystemExit) as exc:
        parse_and_validate(["Melbourne", "NOR", "McLaren", "--provider", "chatgpt"])

    assert exc.value.code == 2
    assert diagnostic in capsys.readouterr().err


@pytest.mark.parametrize("profile", [None, "fast", "rich"])
def test_chatgpt_entrypoint_uses_maintained_engine_without_key(
    monkeypatch, tmp_path, local_args, profile
):
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "a" * 64)
    monkeypatch.setenv("F1_CHATGPT_MODEL", "synthetic-model")
    monkeypatch.delenv("F1_STRAT_PROFILE", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    flags = [arg for arg in local_args if arg != "--no-llm"]
    argv = ["f1-sim", *flags, "--provider", "chatgpt"]
    if profile is not None:
        argv.extend(["--profile", profile])
    monkeypatch.setattr(sys, "argv", argv)
    guarded_import = builtins.__import__
    observed = []
    maintained = ModuleType("scripts.cli.simulate")
    maintained.run_cli = lambda args: observed.append(args) or 0

    def import_engine(name, *args, **kwargs):
        if name == maintained.__name__:
            return maintained
        return guarded_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_engine)

    f1_sim.main()

    [args] = observed
    assert (args.provider, args.profile, args.no_llm) == ("chatgpt", profile or "fast", False)
    assert (args.plan_selection.connection_id, args.plan_selection.model) == (
        "a" * 64,
        "synthetic-model",
    )
    assert "OPENAI_API_KEY" not in os.environ


def test_no_llm_overrides_chatgpt_without_requiring_selection(monkeypatch, tmp_path, local_args):
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.delenv("F1_CHATGPT_CONNECTION_ID", raising=False)
    monkeypatch.delenv("F1_CHATGPT_MODEL", raising=False)

    args = parse_and_validate([*local_args, "--provider", "chatgpt"])

    assert args.no_llm and args.provider is None and args.plan_selection is None


def test_no_llm_keeps_provider_unset_during_pmv_import(monkeypatch, tmp_path, local_args):
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("F1_LLM_PROVIDER=openai\n", encoding="utf-8")
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.delenv("F1_LLM_PROVIDER")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "0")
    monkeypatch.setattr(sys, "argv", ["f1-sim", *local_args, "--provider", "typo"])
    observed = []
    pmv = ModuleType("scripts.run_simulation_cli")
    pmv.main = lambda: observed.append((os.getenv("F1_LLM_PROVIDER"), sys.argv[1:]))
    original_import = builtins.__import__

    def import_pmv(name, *args, **kwargs):
        if name == "scripts.run_simulation_cli":
            load_dotenv(dotenv_path)
            assert "F1_LLM_PROVIDER" not in os.environ
            return pmv
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_pmv)

    f1_sim.main()

    [(provider, argv)] = observed
    assert provider is None
    assert "--no-llm" in argv and "--provider" not in argv
    assert os.environ["PYTHON_DOTENV_DISABLED"] == "0"


@pytest.mark.parametrize(("choice", "expected"), [(0, None), (2, "lmstudio")])
def test_interactive_rich_launch_carries_choice_to_simulation(
    monkeypatch, tmp_path, local_args, choice, expected
):
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr(pickers, "_arrow_pick", lambda *a, **kw: choice)
    monkeypatch.setattr(pickers.Confirm, "ask", lambda *a, **kw: False)
    argv = [arg for arg in local_args if arg != "--no-llm"]

    args = parse_and_validate(argv, interactive=True)

    assert args.provider == expected
    assert args.no_llm is (expected is None)
    runner_args = f1_sim._runner_arguments(args)
    assert ("--no-llm" in runner_args) is (expected is None)
    assert ("--provider" in runner_args) is (expected is not None)
    assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize(
    "selection,options,diagnostic",
    [
        (["../Barcelona", "NOR", "McLaren"], [], "Grand Prix must be a single folder name"),
        (["Missing", "NOR", "McLaren"], [], "cannot read raw lap data for Missing"),
        (["Barcelona", "ZZZ", "McLaren"], [], "driver ZZZ is not present"),
        (["Barcelona", "NOR", "Ferrari"], [], "does not match driver NOR"),
        (None, ["--rival", "ZZZ"], "rival ZZZ is not present"),
        (None, ["--rival", "nor"], "the rival must be a different driver"),
        (None, ["--laps", "0"], "--laps must be a positive lap number"),
        (None, ["--laps", "4-2"], "last lap must be greater than or equal to the first"),
        (None, ["--laps", "1-4"], "this driver's data ends at lap 3"),
        (None, ["--laps", "2"], "selected range contains no complete lap"),
        (None, ["--year", "2024"], "unsupported season 2024"),
    ],
)
def test_preflight_rejects_bad_race_selection(local_args, selection, options, diagnostic, capsys):
    argv = [*(selection or local_args[:3]), *local_args[3:], *options]
    with pytest.raises(SystemExit) as exc:
        parse_and_validate(argv)
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "f1-sim: error:" in error
    assert diagnostic in error


@pytest.mark.parametrize(
    "raw_year,featured_years,diagnostic",
    [
        (None, [2025], "cannot verify raw race season"),
        (2024, [2025], "unsupported raw race season 2024"),
        (2025, None, "cannot verify featured parquet season"),
        (2025, [2025, 2024], "featured parquet must contain only Year=2025"),
    ],
)
def test_preflight_rejects_unverified_seasons(
    local_args, strategy_input_paths, raw_year, featured_years, diagnostic, capsys
):
    metadata, featured = strategy_input_paths
    if raw_year is None:
        metadata.unlink()
    else:
        metadata.write_text(f'{{"year": {raw_year}}}', encoding="utf-8")
    if featured_years is None:
        featured.unlink()
    else:
        pd.DataFrame({"Year": featured_years}).to_parquet(featured)

    with pytest.raises(SystemExit) as exc:
        parse_and_validate(local_args)
    assert exc.value.code == 2
    assert f"f1-sim: error: {diagnostic}" in capsys.readouterr().err


@pytest.mark.parametrize("laps,expected", [(None, None), ("1", (1, 1)), ("1-3", (1, 3))])
def test_preflight_returns_canonical_custom_inputs(
    local_args, strategy_input_paths, laps, expected
):
    metadata, featured = strategy_input_paths
    argv = ["Barcelona", " nor ", " mclaren ", *local_args[3:], "--rival", " ver "]
    if laps is not None:
        argv.extend(["--laps", laps])
    original_argv = sys.argv[:]

    args = parse_and_validate(argv)

    assert sys.argv == original_argv
    assert (args.gp_name, args.year) == ("Barcelona", 2025)
    assert (args.driver, args.team, args.rival) == ("NOR", "McLaren", "VER")
    assert (args.raw_dir, args.featured) == (str(metadata.parent.parent), str(featured))
    assert (args.laps, args.lap_range) == (laps, expected)
    assert args.no_first_run and args.no_llm


def test_custom_inputs_do_not_prepare_a_second_race(monkeypatch, local_args, tmp_path):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "unused cache"))
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    argv = [arg for arg in local_args if arg != "--no-first-run"]

    args = parse_and_validate(argv)

    assert args.no_first_run
    assert not (tmp_path / "unused cache").exists()


@pytest.mark.parametrize("skip", ["flag", "environment"])
def test_no_first_run_requires_local_race_data(monkeypatch, tmp_path, capsys, skip):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    argv = ["Miami", "NOR", "McLaren", "--no-llm"]
    if skip == "flag":
        argv.append("--no-first-run")
    else:
        monkeypatch.setenv("F1_STRAT_NO_FIRST_RUN", "1")

    with pytest.raises(SystemExit) as exc:
        parse_and_validate(argv)

    assert exc.value.code == 2
    assert "cannot read raw lap data for Miami_Gardens" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("previous_provider", ["lmstudio", None])
def test_offline_preflight_keeps_dotenv_paths_and_restores_provider(
    monkeypatch, tmp_path, local_args, strategy_input_paths, previous_provider
):
    metadata, custom_featured = strategy_input_paths
    data_root = tmp_path / "dotenv data"
    raw_dir = data_root / "raw" / "2025"
    featured = data_root / "processed" / "laps_featured_2025.parquet"
    shutil.copytree(metadata.parent, raw_dir / "Barcelona")
    featured.parent.mkdir()
    shutil.copyfile(custom_featured, featured)
    (tmp_path / ".env").write_text(
        f"F1_STRAT_DATA_ROOT={data_root.as_posix()}\nF1_LLM_PROVIDER=openai\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(f1_sim, "_REPO_ROOT", tmp_path)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("F1_STRAT_DATA_ROOT")
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    if previous_provider is None:
        monkeypatch.delenv("F1_LLM_PROVIDER")

    args = parse_and_validate([*local_args[:3], "--no-first-run", "--no-llm", "--provider", "typo"])

    assert args.no_llm and args.provider is None
    assert (args.raw_dir, args.featured) == (str(raw_dir), str(featured))
    assert os.environ["F1_STRAT_DATA_ROOT"] == data_root.as_posix()
    assert os.environ.get("F1_LLM_PROVIDER") == previous_provider


def test_preflight_prepares_selected_race_before_reading_laps(
    monkeypatch, tmp_path, local_args, strategy_input_paths
):
    custom_metadata, custom_featured = strategy_input_paths
    root = tmp_path / "cold cache"
    raw_dir = root / "raw" / "2025"
    race_dir = raw_dir / "Barcelona"
    featured = root / "processed" / "laps_featured_2025.parquet"

    def populate_cache(year, gp_name, show_progress=True):
        assert (year, gp_name, show_progress) == (2025, "Barcelona", True)
        race_dir.mkdir(parents=True)
        featured.parent.mkdir()
        (race_dir / "laps.parquet").write_bytes(
            custom_metadata.with_name("laps.parquet").read_bytes()
        )
        (race_dir / "metadata.json").write_bytes(custom_metadata.read_bytes())
        featured.write_bytes(custom_featured.read_bytes())
        return race_dir

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(root))
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.setattr(data_cache, "ensure_strategy_data", populate_cache, raising=False)

    args = parse_and_validate([*local_args[:3], "--no-llm", "--laps", "1-3"])

    assert (args.raw_dir, args.featured) == (str(raw_dir), str(featured))
    assert args.no_first_run and args.lap_range == (1, 3)
