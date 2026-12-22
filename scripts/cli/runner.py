"""scripts/cli/runner.py

Subprocess helpers and mode-handler functions for the F1 CLI launcher.

Functions
---------
build_sim_cmd(race, driver, team, laps, provider, year, script_dir, rival) → list[str]
    Build the argv list for run_simulation_cli.py.

run_subprocess(cmd) → int
    Execute the simulation subprocess with the current terminal (real-time output).

run_single(races, repo_root, script_dir)
    Interactive wizard → single-driver simulation.

run_h2h(races, repo_root, script_dir)
    Interactive wizard → full sim for Driver 1, Driver 2 tracked as rival.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from rich.panel import Panel
from rich.rule import Rule

from scripts.cli.run_result import RunResult

from .pickers import (
    _calendar_order,
    _load_driver_data,
    pick_driver,
    pick_laps,
    pick_provider,
    pick_race,
    pick_rival_code,
)
from .theme import F1_AMBER, F1_GREEN, F1_RED, F1_WHITE, console

if TYPE_CHECKING:
    from scripts.cli.worker import PersistentSimulationWorker

# ─────────────────────────────────────────────────────────────────────────────
# Subprocess helpers
# ─────────────────────────────────────────────────────────────────────────────


def build_sim_cmd(
    race: str,
    driver: str,
    team: str,
    laps: str | None,
    provider: str,
    year: int = 2025,
    script_dir: Path | None = None,
    rival: str | None = None,
    radio_every: int = 0,
) -> list[str]:
    """Return the argv list for f1-sim with the selected run parameters."""
    if script_dir is None:
        script_dir = Path(__file__).resolve().parent.parent  # scripts/

    sim_script = str(script_dir / "f1_sim.py")
    cmd = [sys.executable, sim_script, race, driver, team, "--year", str(year)]

    if provider == "no-llm":
        cmd.append("--no-llm")
    else:
        cmd.extend(["--provider", provider])

    if laps:
        cmd.extend(["--laps", laps])

    if rival:
        cmd.extend(["--rival", rival.upper()])

    if radio_every > 0:
        cmd.extend(["--radio-every", str(radio_every)])

    return cmd


def run_subprocess(cmd: list[str]) -> int:
    """Run a simulation subprocess inheriting the terminal (real-time Rich output).

    Passes PYTHONIOENCODING=utf-8 so box-drawing chars render correctly on
    Windows terminals regardless of the system code page.
    """
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    return subprocess.run(cmd, env=env).returncode


# ─────────────────────────────────────────────────────────────────────────────
# Mode handlers
# ─────────────────────────────────────────────────────────────────────────────


def _run_validated_simulation(
    cmd: list[str],
    worker: PersistentSimulationWorker,
    *,
    request_id: str,
    t0_ns: int,
) -> RunResult | None:
    """Validate the public f1-sim arguments before dispatching to the worker."""
    from scripts.f1_sim import parse_and_validate

    try:
        args = parse_and_validate(cmd[2:], prog="f1-strat")
    except SystemExit:
        return None
    return worker.run(args, cmd, request_id=request_id, t0_ns=t0_ns)


def _completion_status(result: RunResult) -> tuple[str, str, bool]:
    """Describe a run without treating process status as lap-level evidence."""
    if result.process_status == 130:
        raise KeyboardInterrupt
    if result.used_fallback:
        if not result.fallback_started:
            return (
                f"One-shot fallback could not start (rc={result.process_status}); no simulation ran.",
                F1_AMBER,
                False,
            )
        return (
            f"One-shot fallback exited with status {result.process_status}, but its "
            "lap-level status is unknown to the parent; inspect the summary above.",
            F1_AMBER,
            False,
        )
    if result.lap_status_counts is None:
        return (
            f"Simulation worker failed before returning lap status (rc={result.process_status}); "
            "the run was not retried.",
            F1_AMBER,
            False,
        )

    counts = result.lap_status_counts
    non_ok = sum(counts.get(status, 0) for status in ("ERROR", "DNF", "INCOMPLETE"))
    if (
        result.process_status != 0
        or non_ok
        or not counts.get("OK")
        or result.worker_healthy is False
    ):
        details = ", ".join(
            f"{counts.get(status, 0)} {label}"
            for status, label in (
                ("ERROR", "errors"),
                ("DNF", "DNFs"),
                ("INCOMPLETE", "incomplete"),
            )
            if counts.get(status, 0)
        )
        if result.error_type is not None:
            details = ", ".join(filter(None, (details, f"run stopped with {result.error_type}")))
        elif result.worker_healthy is False:
            details = ", ".join(filter(None, (details, "worker retired after storage failure")))
        detail = f" ({details})" if details else ""
        return f"Completed with errors{detail} (rc={result.process_status})", F1_AMBER, False

    return "Simulation completed successfully", F1_GREEN, True


def _show_single_result(result: RunResult) -> None:
    status, color, clean = _completion_status(result)
    if not clean:
        console.print(f"  [{color}]{status}[/{color}]")


def _pick_prepared_race(races: list[str]) -> Path | None:
    """Prepare the selected round before opening the participant menu."""
    from src.f1_strat_manager.data_cache import ensure_strategy_assets, get_data_root

    race = pick_race(races)
    try:
        skip_setup = os.environ.get("F1_STRAT_NO_FIRST_RUN") == "1"
        if skip_setup or race not in _calendar_order(2025):
            race_dir = get_data_root() / "raw" / "2025" / race
            if not skip_setup and (race_dir / "laps.parquet").is_file():
                ensure_strategy_assets(2025, race)
        else:
            from src.f1_strat_manager.data_cache import ensure_strategy_data

            race_dir = ensure_strategy_data(2025, race, show_progress=True)
        if not (race_dir / "laps.parquet").is_file():
            raise FileNotFoundError(f"missing lap data at {race_dir}")
    except (OSError, RuntimeError, ValueError) as error:
        console.print(f"  Could not prepare {race} 2025. {error}", style=F1_AMBER, markup=False)
        return None
    return race_dir


def run_single(
    races: list[str], repo_root: Path, script_dir: Path, worker: PersistentSimulationWorker
) -> None:
    """Collect one driver's parameters and dispatch the validated run."""
    race_dir = _pick_prepared_race(races)
    if race_dir is None:
        return
    race, raw_dir = race_dir.name, race_dir.parent
    drv, team = pick_driver("Driver", repo_root, race, raw_dir=raw_dir)
    drivers = _load_driver_data(repo_root, race, raw_dir=raw_dir)
    driver_data = drivers.get(drv) if drivers else None
    if driver_data is None:
        console.print(
            f"  [yellow]No raw lap data for {drv} at {race}; simulation was not started.[/yellow]"
        )
        return
    valid_laps = driver_data[1]
    laps = pick_laps(max(valid_laps), valid_laps)
    provider = pick_provider(repo_root / ".env")
    t0_ns = time.perf_counter_ns()
    request_id = uuid4().hex

    console.print()
    console.print(Rule(style=F1_RED))
    console.print()
    console.print(
        "  [dim]Initializing engine — NLP models loading, this may take a few seconds…[/dim]"
    )
    console.print()

    cmd = build_sim_cmd(
        race,
        drv,
        team,
        laps,
        provider,
        script_dir=script_dir,
    )
    cmd.extend(["--raw-dir", str(raw_dir), "--no-first-run"])
    result = _run_validated_simulation(cmd, worker, request_id=request_id, t0_ns=t0_ns)
    if result is not None:
        _show_single_result(result)


def run_h2h(
    races: list[str], repo_root: Path, script_dir: Path, worker: PersistentSimulationWorker
) -> None:
    """Full sim for Driver 1; Driver 2 is tracked as a rival in the same run."""
    console.print()
    console.print(
        f"  [bold {F1_WHITE}]Head-to-Head setup[/bold {F1_WHITE}]  "
        f"[dim]full simulation for Driver 1 · Driver 2 tracked as rival[/dim]"
    )

    race_dir = _pick_prepared_race(races)
    if race_dir is None:
        return
    race, raw_dir = race_dir.name, race_dir.parent
    drv1, tm1 = pick_driver("Driver 1  (full simulation)", repo_root, race, raw_dir=raw_dir)
    drivers = _load_driver_data(repo_root, race, raw_dir=raw_dir)
    driver_data = drivers.get(drv1) if drivers else None
    if driver_data is None:
        console.print(
            f"  [yellow]No raw lap data for {drv1} at {race}; simulation was not started.[/yellow]"
        )
        return
    drv2 = pick_rival_code(repo_root, race, drv1, raw_dir=raw_dir)
    if not drv2:
        return
    valid_laps = driver_data[1]
    laps = pick_laps(max(valid_laps), valid_laps)
    provider = pick_provider(repo_root / ".env")
    t0_ns = time.perf_counter_ns()
    request_id = uuid4().hex

    console.print()
    console.print(Rule(style=F1_RED))
    console.print()
    console.print(
        Panel(
            f"[bold {F1_RED}]{drv1}[/bold {F1_RED}]  [dim]{tm1}[/dim]  "
            f"[dim]tracking rival[/dim]  [bold {F1_AMBER}]{drv2}[/bold {F1_AMBER}]",
            border_style=F1_RED,
            expand=False,
            padding=(0, 2),
        )
    )
    console.print()
    console.print(
        "  [dim]Initializing engine — NLP models loading, this may take a few seconds…[/dim]"
    )
    console.print()

    cmd = build_sim_cmd(
        race,
        drv1,
        tm1,
        laps,
        provider,
        script_dir=script_dir,
        rival=drv2,
    )
    cmd.extend(["--raw-dir", str(raw_dir), "--no-first-run"])
    result = _run_validated_simulation(cmd, worker, request_id=request_id, t0_ns=t0_ns)
    if result is None:
        return

    # ── Summary ───────────────────────────────────────────────────────────────
    status_text, status_color, ok = _completion_status(result)
    status = f"[{status_color}]{status_text}[/{status_color}]"
    console.print()
    console.print(
        Panel(
            f"[bold {F1_WHITE}]{drv1}[/bold {F1_WHITE}] tracking rival "
            f"[bold {F1_AMBER}]{drv2}[/bold {F1_AMBER}]  ·  "
            f"[dim]{race}[/dim]  ·  {status}",
            title="[bold]Head-to-Head complete[/bold]",
            border_style=F1_GREEN if ok else F1_AMBER,
            expand=False,
            padding=(0, 2),
        )
    )
