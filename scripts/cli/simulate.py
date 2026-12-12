"""Compose the opt-in strategy CLI path from a validated argument namespace."""

from __future__ import annotations

import time
from argparse import Namespace
from pathlib import Path

from rich.console import Console

from scripts.cli.setup_run import prewarm_agents, setup_run


def run_simulation(args: Namespace, console: Console | None = None) -> int:
    """Run with an inclusive args.lap_range tuple or None for the full race."""

    console = console or Console()
    with setup_run(no_llm=args.no_llm, provider=args.provider) as mode:
        from scripts.cli.laps import iter_lap_outcomes
        from scripts.cli.race_data import load_race_data
        from scripts.cli.radio import RadioSession
        from scripts.cli.render import LapRenderer, print_race_header
        from scripts.cli.summary import RunSummary

        with console.status("[dim]Loading parquets…[/dim]", spinner="dots"):
            race = load_race_data(
                race_dir=Path(args.raw_dir) / args.gp_name,
                featured_path=Path(args.featured),
                year=args.year,
                driver=args.driver,
                team=args.team,
                interval_seconds=args.interval,
                lap_range=args.lap_range,
            )

        radio = RadioSession(args, race.laps_df, console)
        with console.status("[dim]Loading agents…[/dim]", spinner="dots"):
            prewarm_agents(mode)
        corpus_counts = radio.corpus_counts
        mode_label = mode.label
        if corpus_counts is not None:
            mode_label += f" · radios={corpus_counts[0]}"
        print_race_header(
            console,
            gp_name=args.gp_name,
            driver=args.driver,
            team=args.team,
            mode_label=mode_label,
            lap_start=race.lap_start,
            lap_end=race.lap_end,
            total_laps=race.replay.total_laps,
            rival=args.rival,
        )

        summary = RunSummary()
        renderer = LapRenderer(
            console,
            lap_end=race.lap_end,
            has_rival=args.rival is not None,
            no_llm=args.no_llm,
            tyre_allocation=race.tyre_allocation,
        )
        started_at = time.monotonic()
        with renderer:
            outcomes = iter_lap_outcomes(
                race,
                radio,
                driver=args.driver,
                profile=mode.profile,
                rival=args.rival,
                on_start=renderer.start_lap,
            )
            for outcome in outcomes:
                rendered = renderer.render(outcome)
                summary.record(rendered)

        return summary.print(
            console,
            elapsed_s=time.monotonic() - started_at,
            corpus_counts=corpus_counts,
            verbose=args.verbose,
        )


def run_cli(args: Namespace, console: Console | None = None) -> int:
    """Run the validated CLI and convert Ctrl+C to the conventional exit code."""
    console = console or Console()
    try:
        return run_simulation(args, console)
    except KeyboardInterrupt:
        console.print()
        console.print("  [italic dim]Interrupted.[/italic dim]")
        console.print()
        return 130


def main() -> None:
    """Validate with the public preflight, then run the independent path."""
    from scripts.f1_sim import parse_and_validate

    args = parse_and_validate(prog="python -m scripts.cli.simulate")
    status = run_cli(args)
    if status:
        raise SystemExit(status)


if __name__ == "__main__":
    main()
