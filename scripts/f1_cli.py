"""
F1 StratLab: Interactive CLI Launcher

Usage
-----
    python scripts/f1_cli.py

Menu
----
    1  Single Driver   : lap-by-lap strategy for one driver
    2  Head-to-Head    : one run, second driver tracked as rival (--rival)
    3  Quit

All UI logic lives in scripts/cli/:
    theme.py    : colors, console, ASCII banner
    pickers.py  : Rich prompts (mode / race / driver / laps / provider)
    runner.py   : subprocess helpers + mode handlers
"""

from __future__ import annotations

import argparse
import logging as _logging
import sys
import warnings
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

# Ensure UTF-8 on Windows terminals. Some hosts (IDE consoles, pytest's
# capture, certain CI runners) replace sys.stdout/stderr with objects that
# support reconfigure() but raise ValueError/OSError for an unsupported
# combination of args on that particular stream - not worth enumerating for
# a best-effort cosmetic setting; on failure the stream just keeps its
# original encoding.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Silence noisy library output before any heavy imports
warnings.filterwarnings("ignore", message=".*builtin type.*__module__.*")
_logging.getLogger("transformers").setLevel(_logging.ERROR)
_logging.getLogger("setfit").setLevel(_logging.ERROR)
_logging.getLogger("sentence_transformers").setLevel(_logging.ERROR)
_logging.getLogger("torch").setLevel(_logging.ERROR)

# ── Paths ──────────────────────────────────────────────────────────────────────
_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parent

# Also add the repo root (or tool install parent) so `from src.f1_strat_manager…`
# resolves when running from a clone. uv tool install already installs src/* as
# an importable package, so this is a no-op in that case.
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_WIZARD_NAMES = {
    "Rule", "ask_again", "discover_races", "pick_mode", "run_h2h", "run_single",
    "F1_GRAY", "console", "make_banner", "PersistentSimulationWorker",
}


def _load_wizard_imports() -> None:
    """Keep the wizard's imports out of the diagnostic and argument parsing."""
    global Rule, ask_again, discover_races, pick_mode, run_h2h, run_single
    global F1_GRAY, console, make_banner, PersistentSimulationWorker

    if "PersistentSimulationWorker" in globals():
        return

    from rich.rule import Rule

    from scripts.cli.pickers import ask_again, discover_races, pick_mode
    from scripts.cli.runner import run_h2h, run_single
    from scripts.cli.theme import F1_GRAY, console, make_banner
    from scripts.cli.worker import PersistentSimulationWorker


def __getattr__(name: str) -> Any:
    """Preserve access to the launcher's wizard bindings for existing importers."""
    if name not in _WIZARD_NAMES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    _load_wizard_imports()
    return globals()[name]


def package_version() -> str:
    """Read the launcher version even when Rich is unavailable."""
    try:
        return version("f1-strat-manager")
    except PackageNotFoundError:
        return "dev"

# ─────────────────────────────────────────────────────────────────────────────
# Main loop
# ─────────────────────────────────────────────────────────────────────────────


def _run_wizard() -> None:
    """Inner wizard loop. Wrapped by :func:`main` for Ctrl+C handling."""
    from dotenv import load_dotenv

    _load_wizard_imports()
    load_dotenv(_REPO_ROOT / ".env")
    console.print()
    console.print(make_banner())

    # First-run bootstrap: download race data + model weights from HF Hub when
    # the cache is fresh. Editable-dev checkouts (repo has data/raw/2025/<gp>/
    # + data/models/...) short-circuit is_first_run() so this is a no-op for
    # the repo contributor workflow.
    try:
        from src.f1_strat_manager.data_cache import ensure_setup, is_first_run

        if is_first_run():
            ensure_setup()
    except ImportError:
        # Package not installed (extremely rare: only if the user copied
        # scripts/ in isolation). Fall through and let discover_races error.
        pass

    races = discover_races(_REPO_ROOT, year=2025)
    if not races:
        console.print(
            f"\n  [{F1_GRAY}]No races found in data/raw/2025/. "
            f"Run scripts/download_data.py first.[/{F1_GRAY}]\n"
        )
        return

    with PersistentSimulationWorker() as worker:
        while True:
            mode = pick_mode()

            if mode == "quit":
                break
            elif mode == "single":
                run_single(races, _REPO_ROOT, _SCRIPT_DIR, worker)
            elif mode == "h2h":
                run_h2h(races, _REPO_ROOT, _SCRIPT_DIR, worker)

            if not ask_again():
                break

            console.print()
            console.print(Rule(style=F1_GRAY))
            console.print()
            console.print(make_banner())

    console.print()
    console.print(f"  [{F1_GRAY}]Goodbye. Chequered flag.[/{F1_GRAY}]")
    console.print()


def main() -> None:
    """Console-script entry point (see ``[project.scripts]`` in pyproject.toml).

    Wraps :func:`_run_wizard` in a :class:`KeyboardInterrupt` guard so
    Ctrl+C anywhere in the wizard (arrow pickers, ``Prompt.ask`` calls,
    the simulation subprocess) prints a single-line ``Interrupted.`` in
    italic dim and exits with status 130, the conventional SIGINT code,
    instead of leaking a stack trace.
    """
    parser = argparse.ArgumentParser(
        prog="f1-strat",
        description="F1 StratLab interactive launcher",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {package_version()}",
    )
    parser.add_argument("--doctor", action="store_true", help="Check installation readiness")
    args = parser.parse_args()

    try:
        if args.doctor:
            from scripts.cli.doctor import run_doctor

            sys.exit(run_doctor(_REPO_ROOT))
        _run_wizard()
    except KeyboardInterrupt:
        if args.doctor:
            print("Interrupted.", file=sys.stderr)
            sys.exit(130)
        console.print()
        console.print(f"  [italic {F1_GRAY}]Interrupted.[/italic {F1_GRAY}]")
        console.print()
        sys.exit(130)


if __name__ == "__main__":
    main()
