"""Headless CLI simulation demo for the F1 StratLab agent pipeline.

The command loads a race from ``data/raw/<year>/<gp_name>/`` and iterates lap
by lap through ``RaceReplayEngine``. Each lap builds a ``RaceState``, runs one
inference through the shared engine with either rich LLM synthesis or the
deterministic ``--no-llm`` profile, and renders a live Rich table.

Usage
-----
    f1-sim <gp_name> <driver> <team> [options]

Examples
--------
    # No LLM synthesis, prints Monte Carlo scores only (no LM Studio required)
    f1-sim Melbourne NOR McLaren --no-llm

    # Laps 15-25 with a local LM Studio model
    f1-sim Sakhir NOR McLaren --laps 15-25 --provider lmstudio

    # Custom data paths
    f1-sim Monaco LEC Ferrari --raw-dir data/raw/2025 \\
        --featured data/processed/laps_featured_2025.parquet

Output columns
--------------
    Lap | Cmpd | Life | Action | Conf | STAY / PIT / UDCT / OVCT | Reasoning
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parent
_SUPPORTED_STRATEGY_YEAR = 2025
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
from scripts.cli.theme import package_version  # noqa: E402


def _parse_laps(value: str | None, parser: argparse.ArgumentParser) -> tuple[int, int] | None:
    """Parse a positive single lap or ascending inclusive range."""
    if value is None:
        return None
    match = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?", value)
    if match is None:
        parser.error("--laps must be a positive lap number or ascending range, such as 5-7")
    try:
        start = int(match.group(1))
        end = int(match.group(2) or start)
    except ValueError:
        parser.error("lap numbers are too large")
    if end < start:
        parser.error("the last lap must be greater than or equal to the first")
    return start, end


def _resolve_data_paths(args: argparse.Namespace) -> tuple[Path, Path]:
    """Resolve the same local paths for preflight and the simulation runner."""
    if args.raw_dir and args.featured:
        return Path(args.raw_dir), Path(args.featured)

    from src.f1_strat_manager.data_cache import get_data_root

    data_root = get_data_root()
    raw_dir = Path(args.raw_dir) if args.raw_dir else data_root / "raw" / str(args.year)
    featured = (
        Path(args.featured)
        if args.featured
        else data_root / "processed" / f"laps_featured_{args.year}.parquet"
    )
    return raw_dir, featured


def _verify_raw_season(race_dir: Path, parser: argparse.ArgumentParser) -> None:
    """Require the selected race's metadata to identify its season."""
    metadata_path = race_dir / "metadata.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        parser.error(f"cannot verify raw race season from {metadata_path}. Check --raw-dir.")

    year = metadata.get("year") if isinstance(metadata, dict) else None
    if isinstance(year, str) and re.fullmatch(r"[0-9]{4}", year):
        year = int(year)
    if type(year) is not int:
        parser.error(f"cannot verify raw race season. {metadata_path} must declare a year.")
    if year != _SUPPORTED_STRATEGY_YEAR:
        parser.error(
            f"unsupported raw race season {year} in {metadata_path}. "
            f"Strategy CLI inference supports {_SUPPORTED_STRATEGY_YEAR} only."
        )


def _verify_featured_season(featured: Path, parser: argparse.ArgumentParser) -> None:
    """Check every Year value without loading the other parquet columns."""
    invalid_column = (
        f"cannot verify featured parquet season. {featured} must have a readable Year column."
    )
    try:
        import pandas as pd

        frame = pd.read_parquet(featured, columns=["Year"])
    except (ImportError, OSError, ValueError, TypeError, NotImplementedError):
        parser.error(invalid_column)

    if list(frame.columns) != ["Year"]:
        parser.error(invalid_column)
    years = frame["Year"]
    if years.empty or years.isna().any():
        parser.error(
            f"cannot verify featured parquet season. {featured} must have a Year on every row."
        )
    if not years.isin([_SUPPORTED_STRATEGY_YEAR]).all():
        parser.error(
            f"featured parquet must contain only Year={_SUPPORTED_STRATEGY_YEAR}. "
            f"Check --featured ({featured})."
        )


def _prepare_strategy_cache(
    args: argparse.Namespace, raw_dir: Path, featured: Path, parser: argparse.ArgumentParser
) -> Path:
    """Prepare default inputs while preserving explicit local file selections."""
    from scripts.cli.pickers import _calendar_order
    from src.f1_strat_manager.data_cache import race_folder

    requested = raw_dir / args.gp_name
    folder = race_folder(args.year, args.gp_name)
    race_dir = (
        requested if args.raw_dir or (requested / "laps.parquet").is_file() else raw_dir / folder
    )
    if args.no_first_run or os.environ.get("F1_STRAT_NO_FIRST_RUN") == "1":
        return race_dir

    if args.raw_dir or (race_dir / "metadata.json").is_file():
        _verify_raw_season(race_dir, parser)
    if args.featured or featured.is_file():
        _verify_featured_season(featured, parser)

    try:
        if not args.raw_dir and race_dir.name in _calendar_order(args.year):
            from src.f1_strat_manager.data_cache import ensure_strategy_data

            return ensure_strategy_data(args.year, race_dir.name, show_progress=True)
        if not args.featured and (race_dir / "laps.parquet").is_file():
            from src.f1_strat_manager.data_cache import ensure_strategy_assets

            ensure_strategy_assets(args.year, args.gp_name)
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(f"could not prepare {args.gp_name} {args.year}. {error}")
    return race_dir


def _runner_arguments(args: argparse.Namespace) -> list[str]:
    """Rebuild validated arguments with FIA codes in the runner's canonical case."""
    result = [args.gp_name, args.driver.upper(), args.team]
    if args.raw_dir:
        result.extend(["--raw-dir", args.raw_dir])
    if args.featured:
        result.extend(["--featured", args.featured])
    if args.no_first_run:
        result.append("--no-first-run")
    if args.laps:
        result.extend(["--laps", args.laps])
    if args.no_llm:
        result.append("--no-llm")
    if args.provider:
        result.extend(["--provider", args.provider])
    if args.interval:
        result.extend(["--interval", str(args.interval)])
    if args.radio_every:
        result.extend(["--radio-every", str(args.radio_every)])
    if args.no_real_radios:
        result.append("--no-real-radios")
    if args.whisper_model != "turbo":
        result.extend(["--whisper-model", args.whisper_model])
    if args.rival:
        result.extend(["--rival", args.rival.upper()])
    if args.verbose:
        result.append("--verbose")
    return result


def _build_parser(prog: str) -> argparse.ArgumentParser:
    """Define the argument surface shared by both simulation paths."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="F1 StratLab headless CLI simulation demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("gp_name", help="Grand Prix folder name, such as Melbourne")
    parser.add_argument("driver", help="FIA three-letter driver code, such as NOR")
    parser.add_argument("team", help="Team name stored in the laps parquet")
    parser.add_argument(
        "--year",
        type=int,
        default=_SUPPORTED_STRATEGY_YEAR,
        help=f"Strategy inference season (only {_SUPPORTED_STRATEGY_YEAR} is supported)",
    )
    parser.add_argument(
        "--raw-dir",
        default=None,
        help=(
            "Base directory for raw race parquets (default: <data_root>/raw/<year>); "
            "the selected race metadata must declare 2025"
        ),
    )
    parser.add_argument(
        "--featured",
        default=None,
        help=(
            "Path to featured parquet for agent RSM adapters "
            "(default: <data_root>/processed/laps_featured_<year>.parquet); "
            "its Year column must contain only 2025"
        ),
    )
    parser.add_argument(
        "--no-first-run",
        action="store_true",
        help=(
            "Skip the first-run Hugging Face Hub download check. Useful for CI "
            "or when the data cache is already populated out-of-band."
        ),
    )
    parser.add_argument(
        "--laps",
        default=None,
        help="Lap range to simulate, e.g. 15-40 (default: all laps)",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip LLM synthesis and print MC scores only (no LM Studio required)",
    )
    parser.add_argument(
        "--profile",
        choices=("rich", "fast"),
        help="Specialist explanations every lap (rich) or event-driven synthesis (fast).",
    )
    parser.add_argument(
        "--provider",
        metavar="{lmstudio,openai,chatgpt}",
        help=(
            "LLM provider for this run. Overrides F1_LLM_PROVIDER. "
            "ChatGPT uses a saved selection or F1_CHATGPT_CONNECTION_ID and F1_CHATGPT_MODEL."
        ),
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help=(
            "Pause between laps in seconds (default: 0.0, no pause). "
            "E.g. --interval 2.0 pauses 2 s after each lap row is printed."
        ),
    )
    parser.add_argument(
        "--radio-every",
        type=int,
        default=0,
        metavar="N",
        help=(
            "Simulate a radio/RCM event every N laps to activate NLP agents "
            "(e.g. --radio-every 5). 0 = disabled (default). Suppressed when "
            "the real radio corpus loads successfully."
        ),
    )
    parser.add_argument(
        "--no-real-radios",
        action="store_true",
        help=(
            "Skip the static OpenF1 radio corpus and Whisper transcription. "
            "Falls back to the synthetic --radio-every generator. Useful for "
            "smoke tests on machines without the data tree or without GPU."
        ),
    )
    parser.add_argument(
        "--whisper-model",
        default="turbo",
        metavar="NAME",
        help=(
            "Whisper model name passed to RadioPipelineRunner (default: turbo). "
            "Smaller variants like 'base' or 'small' trade accuracy for speed."
        ),
    )
    parser.add_argument(
        "--rival",
        default=None,
        metavar="CODE",
        help=(
            "FIA three-letter code of a driver to track as rival (e.g. VER). "
            "Adds a Rival column and shows their position / compound / interval."
        ),
    )
    parser.add_argument("--verbose", action="store_true", help="Print full per-lap tracebacks")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {package_version()}",
    )
    return parser


def parse_and_validate(
    argv: list[str] | None = None, *, prog: str = "f1-sim", interactive: bool = False
) -> argparse.Namespace:
    """Return checked data paths, canonical race selections and inclusive lap bounds.

    The parser handles help, version and argument errors before either runner is loaded.
    """
    parser = _build_parser(prog)
    args = parser.parse_args(argv)

    if args.year != _SUPPORTED_STRATEGY_YEAR:
        parser.error(
            f"unsupported season {args.year}. "
            f"Strategy CLI inference supports {_SUPPORTED_STRATEGY_YEAR} only."
        )

    if not args.gp_name.rstrip(" .") or any(char in args.gp_name for char in "/\\:\0"):
        parser.error("Grand Prix must be a single folder name")

    lap_range = _parse_laps(args.laps, parser)
    from scripts.cli.pickers import resolve_launch_provider
    from scripts.cli.setup_run import load_cli_env
    from src.f1_strat_manager.plan_selection import require_plan_selection
    from src.f1_strat_manager.provider import ProviderError
    from src.f1_strat_manager.provider import resolve_launch_provider as resolve_provider

    if args.provider is not None:
        try:
            resolve_provider(args.provider, no_llm=args.no_llm)
        except ProviderError:
            parser.error(
                "--provider must be openai, lmstudio or chatgpt. Use --no-llm to skip inference."
            )

    dotenv_path = _REPO_ROOT / ".env"
    load_cli_env(dotenv_path, no_llm=args.no_llm)
    args.plan_selection = None
    if not args.no_llm and (args.provider or os.getenv("F1_LLM_PROVIDER")) == "chatgpt":
        try:
            args.plan_selection = require_plan_selection()
        except ProviderError as error:
            parser.error(str(error))
    raw_dir, featured = _resolve_data_paths(args)
    race_dir = _prepare_strategy_cache(args, raw_dir, featured, parser)
    args.gp_name = race_dir.name
    raw_dir = race_dir.parent

    from scripts.cli.pickers import _load_driver_data

    driver_data = _load_driver_data(_REPO_ROOT, args.gp_name, args.year, raw_dir)
    if driver_data is None:
        parser.error(f"cannot read raw lap data for {args.gp_name}; check --raw-dir")
    driver_code = args.driver.strip().upper()
    if driver_code not in driver_data:
        parser.error(f"driver {driver_code} is not present at {args.gp_name}")
    expected_team, valid_laps = driver_data[driver_code]
    if args.team.strip().casefold() != expected_team.casefold():
        parser.error(
            f"team {args.team!r} does not match driver {driver_code} at {args.gp_name}; "
            f"expected {expected_team}"
        )
    args.driver = driver_code
    args.team = expected_team

    if args.rival is not None:
        rival_code = args.rival.strip().upper()
        if not rival_code:
            parser.error("the rival code cannot be empty")
        if rival_code == driver_code:
            parser.error("the rival must be a different driver")
        if rival_code not in driver_data:
            parser.error(f"rival {rival_code} is not present at {args.gp_name}")
        args.rival = rival_code

    max_lap = max(valid_laps)
    if lap_range is not None:
        if lap_range[1] > max_lap:
            parser.error(f"this driver's data ends at lap {max_lap}")
        if not any(lap_range[0] <= lap <= lap_range[1] for lap in valid_laps):
            parser.error("the selected range contains no complete lap for this driver")

    _verify_raw_season(race_dir, parser)
    _verify_featured_season(featured, parser)
    try:
        args.provider = resolve_launch_provider(
            args.provider,
            no_llm=args.no_llm,
            dotenv_path=dotenv_path,
            interactive=interactive,
            allow_chatgpt=True,
        )
    except ProviderError as error:
        parser.error(f"{error} Use --provider with openai, lmstudio or chatgpt, or use --no-llm.")
    except (EOFError, KeyboardInterrupt):
        parser.exit(130, "\nInterrupted.\n")
    if args.provider == "chatgpt" and args.plan_selection is None:
        try:
            args.plan_selection = require_plan_selection()
        except ProviderError as error:
            parser.error(str(error))
    args.no_llm = args.provider is None
    from src.f1_strat_manager.profiles import replay_profile

    requested_profile = args.profile
    if args.provider == "chatgpt" and requested_profile is None:
        requested_profile = os.getenv("F1_STRAT_PROFILE", "fast")
    try:
        args.profile = replay_profile(no_llm=args.no_llm, requested=requested_profile)
    except ValueError as error:
        parser.error(str(error))
    args.raw_dir = str(raw_dir)
    args.featured = str(featured)
    args.no_first_run = True  # The PMV receives the validated paths and skips its bootstrap.
    args.lap_range = lap_range
    return args


def main() -> None:
    """Validate strategy CLI inputs before selecting the simulation runner."""
    args = parse_and_validate(interactive=True)
    if (
        args.provider == "chatgpt"
        or args.profile == "fast"
        or (not args.no_llm and os.getenv("F1_STRAT_COMPUTE_WARMUP") == "1")
    ):
        from scripts.cli.simulate import run_cli

        status = run_cli(args)
        if status:
            raise SystemExit(status)
        return
    dotenv_disabled = "PYTHON_DOTENV_DISABLED"
    previous_dotenv_setting = os.environ.get(dotenv_disabled)
    if args.no_llm:
        # Preflight already loaded the data settings. Prevent the PMV's import
        # from loading the provider that preflight deliberately left out.
        os.environ[dotenv_disabled] = "1"
    try:
        from scripts.run_simulation_cli import main as simulation_main
    finally:
        if args.no_llm:
            if previous_dotenv_setting is None:
                os.environ.pop(dotenv_disabled, None)
            else:
                os.environ[dotenv_disabled] = previous_dotenv_setting

    from src.f1_strat_manager.data_cache import radio_model

    sys.argv = [sys.argv[0], *_runner_arguments(args)]
    # The original runner prepares audio without passing its model selection.
    token = radio_model.set(args.whisper_model)
    try:
        simulation_main()
    finally:
        radio_model.reset(token)


if __name__ == "__main__":
    main()
