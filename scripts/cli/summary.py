"""Accumulate and print a simulation digest after the Rich live view closes."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.traceback import Traceback

if TYPE_CHECKING:
    from rich.console import Console

    from scripts.cli.laps import LapOutcome

_ACTION_COLOURS = {
    "STAY_OUT": "green",
    "PIT_NOW": "red",
    "UNDERCUT": "yellow",
    "OVERCUT": "yellow",
    "ALERT": "cyan",
    "DNF": "grey50",
    "ERROR": "red",
}


class RunSummary:
    """Track only the fields needed for one PMV-style race summary."""

    def __init__(self) -> None:
        self._actions: Counter[str] = Counter()
        self._errors: list[tuple[int, Exception]] = []
        self._timed_laps = 0
        self._lap_seconds = 0.0
        self._first_position: int | None = None
        self._last_position: int | None = None
        self._compound: str | None = None
        self._tyre_life = 0
        self._switches = 0
        self._best = 0.0
        self._worst = 0.0
        self._pit_calls = 0
        self._rag_calls = 0
        self._radio_alerts = 0

    def record(self, outcome: LapOutcome) -> None:
        """Count a history outcome and use successful laps for racing statistics."""
        if outcome.elapsed_s is not None:
            self._timed_laps += 1
            self._lap_seconds += outcome.elapsed_s
        if outcome.status != "OK":
            self._actions[outcome.status] += 1
            if outcome.error is not None:
                self._errors.append((outcome.lap_num, outcome.error))
            return

        recommendation = outcome.recommendation
        telemetry = outcome.telemetry
        outputs = outcome.agent_outputs
        assert recommendation is not None and telemetry is not None and outputs is not None
        self._actions[recommendation.action] += 1
        if self._first_position is None:
            self._first_position = telemetry.position
        self._last_position = telemetry.position
        if self._compound is not None and self._compound != telemetry.compound:
            self._switches += 1
        self._compound = telemetry.compound
        self._tyre_life = telemetry.tyre_life
        lap_time = telemetry.lap_time_s
        if lap_time:
            self._best = min(self._best, lap_time) if self._best else lap_time
            self._worst = max(self._worst, lap_time) if self._worst else lap_time

        self._pit_calls += int(outputs["pit_out"] is not None)
        self._rag_calls += int(bool(outputs["regulation_context"]))
        self._radio_alerts += len(getattr(outputs["radio_out"], "alerts", []) or [])

    def _position_line(self) -> Text:
        if self._first_position is None or self._last_position is None:
            return Text("—", style="dim")
        delta = self._first_position - self._last_position
        delta_text = f"{delta:+d}" if delta else "±0"
        delta_style = "green" if delta > 0 else "red" if delta < 0 else "dim"
        return Text.assemble(
            (f"P{self._first_position}", "bright_white"),
            (" → ", "dim"),
            (f"P{self._last_position}", "bright_white"),
            "  ",
            (delta_text, delta_style),
        )

    def _agent_line(self, corpus_counts: tuple[int, int] | None) -> str:
        source = "[white]synthetic[/white]"
        if corpus_counts is not None:
            radios, rcms = corpus_counts
            source = f"[white]corpus[/white][dim]/{radios}r·{rcms}rcm[/dim]"
        return (
            f"[dim]pit[/dim] [white]{self._pit_calls}[/white]  "
            f"[dim]rag[/dim] [white]{self._rag_calls}[/white]  "
            f"[dim]radio alerts[/dim] [white]{self._radio_alerts}[/white]  "
            f"[dim]radio src[/dim] {source}"
        )

    def _timing_line(self, elapsed_s: float) -> str:
        average = self._lap_seconds / self._timed_laps if self._timed_laps else 0.0
        best = f"{self._best:.3f}s" if self._best else "—"
        worst = f"{self._worst:.3f}s" if self._worst else "—"
        return (
            f"[dim]wallclock[/dim] [white]{elapsed_s:.1f}s[/white]  "
            f"[dim]avg/lap[/dim] [white]{average:.1f}s[/white]  "
            f"[dim]best lap[/dim] [green]{best}[/green]  "
            f"[dim]worst lap[/dim] [yellow]{worst}[/yellow]"
        )

    def print(
        self,
        console: Console,
        *,
        elapsed_s: float,
        corpus_counts: tuple[int, int] | None = None,
        verbose: bool = False,
    ) -> int:
        """Print the digest and diagnostics outside Live and return PMV status 0."""
        failures = self._actions["ERROR"]
        dnfs = self._actions["DNF"]
        incomplete = self._actions["INCOMPLETE"]
        non_ok = failures + dnfs + incomplete
        if non_ok and (dnfs or incomplete):
            total_laps = sum(self._actions.values())
            ok_laps = total_laps - non_ok
            status = (
                f"[yellow]{total_laps} lap(s) · {ok_laps} OK · {failures} error(s) · "
                f"{dnfs} DNF · {incomplete} incomplete[/yellow]"
            )
        elif failures:
            status = f"[yellow]{self._timed_laps} lap(s) · {failures} error(s)[/yellow]"
        else:
            status = f"[green]All {self._timed_laps} lap(s) OK[/green]"
        action_mix = "  ".join(
            f"[{colour}]{action}[/{colour}]·{self._actions[action]}"
            for action, colour in _ACTION_COLOURS.items()
            if self._actions[action]
        )
        stint = Text.assemble(
            ("final ", "dim"),
            (self._compound or "—", "bright_white"),
            (f"/{self._tyre_life}  compound switches ", "dim"),
            (str(self._switches), "white"),
        )
        grid = Table.grid(padding=(0, 2), expand=False)
        grid.add_column(style="grey50", justify="right", min_width=10)
        grid.add_column(justify="left")
        grid.add_row("Status", status)
        grid.add_row("Positions", self._position_line())
        grid.add_row("Actions", action_mix or "[dim]none[/dim]")
        grid.add_row("Agents", self._agent_line(corpus_counts))
        grid.add_row("Stint", stint)
        grid.add_row("Timing", self._timing_line(elapsed_s))

        console.print()
        console.print(
            Panel(
                grid,
                title="[bold]Run complete[/bold]",
                title_align="center",
                border_style="yellow" if non_ok else "green",
                padding=(1, 2),
                expand=False,
            )
        )
        if self._errors:
            console.print()
            for lap, error in self._errors:
                message = f" LAP {lap}: {type(error).__name__}: {error}"
                console.print(Text.assemble(("  ✗", "red"), message))
                if verbose:
                    console.print(Traceback.from_exception(type(error), error, error.__traceback__))

        return 0
