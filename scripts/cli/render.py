"""Render strategy lap outcomes with Rich without loading the protected runner."""

from __future__ import annotations

from itertools import islice
from typing import TYPE_CHECKING

from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.rule import Rule
from rich.segment import Segment
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from scripts.cli.laps import LapOutcome

if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import TracebackType
    from typing import Any

    from rich.console import Console, ConsoleOptions, RenderResult

    from scripts.cli.laps import LapTelemetry
    from src.agents.strategy_orchestrator import StrategyRecommendation


ACTION_STYLE: dict[str, str] = {
    "STAY_OUT": "bold green",
    "PIT_NOW": "bold red",
    "UNDERCUT": "bold yellow",
    "OVERCUT": "bold yellow",
    "ALERT": "bold cyan",
}

_PM_SHORT: dict[str, str] = {
    "PUSH": "PUSH",
    "NEUTRAL": "NTRL",
    "MANAGE": "MNGR",
    "LIFT_AND_COAST": "L&C",
}

_RP_SHORT: dict[str, str] = {
    "AGGRESSIVE": "AGG",
    "BALANCED": "BAL",
    "DEFENSIVE": "DEF",
}

_COMPOUND_STYLE: dict[str, str] = {
    "SOFT": "bold red",
    "MEDIUM": "bold yellow",
    "HARD": "white",
    "INTERMEDIATE": "bold green",
    "WET": "bold blue",
    "INT": "bold green",
}

_DRIVER_COLORS: dict[str, str] = {
    "VER": "#0600EF",
    "PER": "#3671C6",  # Red Bull
    "LEC": "#DC0000",
    "SAI": "#FF6B6B",  # Ferrari
    "HAM": "#C0C0C0",
    "RUS": "#E8E8E8",  # Mercedes
    "NOR": "#FF8700",
    "PIA": "#FFB347",  # McLaren
    "ALO": "#00665F",
    "STR": "#2BA572",  # Aston Martin
    "GAS": "#FF87BC",
    "OCO": "#FFC0E3",  # Alpine
    "ALB": "#041E42",
    "SAR": "#1B4F91",
    "COL": "#2E6DB5",  # Williams
    "TSU": "#FFFFFF",
    "RIC": "#F5F5F5",
    "LAW": "#DCDCDC",  # RB
    "BOT": "#52E252",
    "ZHO": "#90EE90",  # Kick Sauber
    "MAG": "#787878",
    "HUL": "#A8A8A8",
    "BEA": "#959595",  # Haas
    "DOO": "#FFB0D3",  # Reserve
}

_DEFAULT_DRIVER_COLOR = "#A259F7"


def _drv_color(code: str) -> str:
    return _DRIVER_COLORS.get(code.upper(), _DEFAULT_DRIVER_COLOR)


def _score_float(v: Any) -> float | None:
    """Read a scalar score or the rich Monte Carlo score field."""
    if isinstance(v, dict):
        score = v.get("score")
        return float(score) if score is not None else None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt_score(score: float | None) -> str:
    """Display a missing score as a dash."""
    return "--" if score is None else f"{score:.3f}"


def _make_table(has_rival: bool = False, show_header: bool = True) -> Table:
    """Use identical widths for the header and independent history rows."""
    table = Table(
        box=None,
        show_lines=False,
        show_header=show_header,
        header_style="bold white",
        expand=False,
        padding=(0, 1),
    )
    table.add_column("Lap", justify="right", style="dim", width=4)
    table.add_column("Tyre", justify="left", width=8)
    table.add_column("Age", justify="right", style="dim", width=4)
    table.add_column("Pos", justify="right", style="dim", width=4)
    table.add_column("Lap (s)", justify="right", width=8)
    table.add_column("Gap Fwd", justify="right", style="dim", width=7)
    if has_rival:
        table.add_column("Rival", justify="left", width=15)
    table.add_column("Decision", justify="left", width=20)
    table.add_column("Plan", justify="left", style="#60a5fa", width=18)
    table.add_column("Conf", justify="right", width=5)
    table.add_column("Stay", justify="right", style="green", width=6)
    table.add_column("Pit", justify="right", style="red", width=6)
    table.add_column("Ucut", justify="right", style="yellow", width=6)
    table.add_column("Ocut", justify="right", style="yellow", width=6)
    table.add_column("Reasoning", min_width=40, max_width=70)
    return table


COL_OK = "green3"

COL_WATCH = "gold1"

COL_ALERT = "red3"

COL_LABEL = "grey70"

COL_DIM = "grey50"

COL_HEADLINE = "bright_white"

GLYPH_OK = "●"

GLYPH_WATCH = "◐"

GLYPH_ALERT = "●"

GLYPH_IDLE = "○"


def _mini_grid() -> Table:
    """Use the same four columns for inference and execution plan rows."""
    t = Table.grid(padding=(0, 1), expand=False)
    t.add_column("glyph", width=1, justify="center")
    t.add_column("label", width=10, justify="left", no_wrap=True)
    t.add_column("headline", width=24, justify="left", no_wrap=True)
    t.add_column("context", justify="left", no_wrap=False)
    return t


def _glyph_for(status: str) -> tuple[str, str]:
    s = (status or "").upper()
    if s in ("PIT_SOON", "HIGH", "ALERT"):
        return GLYPH_ALERT, COL_ALERT
    if s in ("MONITOR", "MEDIUM", "WATCH"):
        return GLYPH_WATCH, COL_WATCH
    if s in ("OK", "LOW", "GOOD"):
        return GLYPH_OK, COL_OK
    return GLYPH_IDLE, COL_DIM


def _pace_status(delta_vs_prev: float) -> str:
    if delta_vs_prev <= 0.0:
        return "OK"
    if delta_vs_prev <= 0.25:
        return "MONITOR"
    return "PIT_SOON"  # reuse the alert bucket (red glyph)


def _idle_row(tbl: Table, label: str, hint: str) -> None:
    tbl.add_row(
        Text(GLYPH_IDLE, style=COL_DIM),
        Text(label, style=COL_DIM),
        Text("idle", style=COL_DIM),
        Text(hint, style=COL_DIM),
    )


_REASONING_PATTERNS: list[tuple[str, str]] = [
    (r"\bSTAY_OUT\b", "bold green"),
    (r"\bPIT_NOW\b", "bold red"),
    (r"\bUNDERCUT\b", "bold yellow"),
    (r"\bOVERCUT\b", "bold yellow"),
    (r"\bALERT\b", "bold cyan"),
    (r"\bP(?:05|10|50|90|95)\b", "bold #60a5fa"),  # blue
    (r"\bArt(?:icle|\.)\s*\d+(?:\.\d+)?(?:\([a-z]\))?", "bold #fbbf24"),  # amber
    (r"\blap[s]?\s+\d+(?:\s*[-–]\s*\d+)?", "#f472b6"),  # pink
    (r"[-+]?\d+(?:\.\d+)?\s*%", "bold #a78bfa"),  # violet
    (r"[-+]\d+(?:\.\d+)?\s*s(?:/lap)?\b", "bold #fb923c"),  # orange
    (r"\b\d+(?:\.\d+)?\s*s(?:/lap)?\b", "#f97316"),  # orange-dim
]


def _style_reasoning(text: str, base_style: str = "") -> Text:
    out = Text(text, style=base_style)
    for pattern, style in _REASONING_PATTERNS:
        out.highlight_regex(pattern, style)
    return out


def _add_reasoning_continuation(tbl: Table, reasoning: str | None) -> None:
    if not reasoning:
        return
    s = " ".join(str(reasoning).split())
    if not s or s.startswith("[stub"):
        return
    if len(s) > 180:
        s = s[:177] + "..."
    tbl.add_row(
        Text(""),
        Text(""),
        Text("↳", style=COL_DIM),
        _style_reasoning(s, base_style=f"italic {COL_DIM}"),
    )


def _add_pace_row(tbl: Table, pace_out) -> None:
    pred = getattr(pace_out, "lap_time_pred", None)
    if pred is None:
        _idle_row(tbl, "Pace", "no prediction — stub")
        return

    dv = getattr(pace_out, "delta_vs_prev", 0.0)
    dm = getattr(pace_out, "delta_vs_median", 0.0)
    p10 = getattr(pace_out, "ci_p10", 0.0)
    p90 = getattr(pace_out, "ci_p90", 0.0)
    ci_half = (p90 - p10) / 2.0

    glyph, g_col = _glyph_for(_pace_status(dv))

    headline = Text()
    headline.append(
        f"Δnext {'+' if dv >= 0 else ''}{dv:.3f}s",
        style=f"bold {COL_OK if dv <= 0 else COL_ALERT}",
    )

    ctx = Text()
    ctx.append(f"pred {pred:.2f}s", style=COL_DIM)
    ctx.append(f"  vs median {'+' if dm >= 0 else ''}{dm:.2f}s", style=COL_DIM)
    ctx.append(f"  ±{ci_half:.2f}s", style=COL_DIM)

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("Pace", style=COL_LABEL),
        headline,
        ctx,
    )


def _add_tire_row(tbl: Table, tire_out) -> None:
    deg = getattr(tire_out, "deg_rate", None)
    p10 = getattr(tire_out, "laps_to_cliff_p10", None)
    p50 = getattr(tire_out, "laps_to_cliff_p50", None)
    p90 = getattr(tire_out, "laps_to_cliff_p90", None)
    wl = getattr(tire_out, "warning_level", "OK")

    if p50 is None:
        _idle_row(tbl, "Tire", "no prediction — stub")
        return

    glyph, g_col = _glyph_for(wl)
    headline = Text(f"cliff in ~{int(p50)} laps", style=f"bold {COL_HEADLINE}")

    ctx = Text()
    if p10 is not None and p90 is not None:
        ctx.append(f"range {int(p10)}–{int(p90)} laps", style=COL_DIM)
    if deg is not None:
        ctx.append(f"  deg {deg:.3f}s/lap", style=COL_DIM)
    ctx.append(f"  {wl}", style=g_col)

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("Tire", style=COL_LABEL),
        headline,
        ctx,
    )


def _add_situation_row(tbl: Table, sit_out) -> None:
    _ot = getattr(sit_out, "overtake_prob", None)
    ot = None if _ot is None else float(_ot) * 100
    sc = float(getattr(sit_out, "sc_prob_3lap", None) or 0.0) * 100
    th = getattr(sit_out, "threat_level", "LOW")

    glyph, g_col = _glyph_for(th)
    headline = Text(f"threat {th}", style=f"bold {g_col}")

    ctx = Text()
    ctx.append("overtake —" if ot is None else f"overtake {ot:.0f}%", style=COL_DIM)
    ctx.append(
        f"  safety car {sc:.0f}%",
        style=COL_WATCH if sc > 15 else COL_DIM,
    )

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("Situation", style=COL_LABEL),
        headline,
        ctx,
    )


def _add_pit_row(tbl: Table, pit_out) -> None:
    if pit_out is None:
        _idle_row(
            tbl,
            "Pit",
            "triggers on cliff pressure, compound change, or problem radio",
        )
        return

    p05 = getattr(pit_out, "stop_duration_p05", None)
    p50 = getattr(pit_out, "stop_duration_p50", None)
    p95 = getattr(pit_out, "stop_duration_p95", None)
    rec = getattr(pit_out, "compound_recommendation", None)
    up = getattr(pit_out, "undercut_prob", None)
    ut = getattr(pit_out, "undercut_target", None)

    glyph, g_col = _glyph_for("WATCH")

    headline = Text()
    if p50 is not None:
        headline.append(f"pit {p50:.2f}s", style=f"bold {COL_HEADLINE}")
    if rec:
        if p50 is not None:
            headline.append("  ", style=COL_DIM)
        headline.append(f"→ {rec}", style=f"bold {COL_WATCH}")
    if p50 is None and not rec:
        headline.append("—", style=f"bold {COL_HEADLINE}")

    ctx = Text()
    if p05 is not None and p95 is not None:
        ctx.append(f"range {p05:.2f}–{p95:.2f}s", style=COL_DIM)
    if up is not None:
        if ctx.plain:
            ctx.append("  ", style=COL_DIM)
        ctx.append(f"undercut {up * 100:.0f}%", style=COL_DIM)
        if ut:
            ctx.append(f" → {ut}", style=COL_WATCH)

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("Pit", style=COL_LABEL),
        headline,
        ctx,
    )


def _add_radio_row(tbl: Table, radio_out) -> None:
    if radio_out is None:
        _idle_row(tbl, "Radio", "no radio/rcm pipeline output")
        return

    n_r = len(getattr(radio_out, "radio_events", []) or [])
    n_rcm = len(getattr(radio_out, "rcm_events", []) or [])
    alrts = getattr(radio_out, "alerts", []) or []

    if alrts:
        parts: list[str] = []
        for a in alrts[:3]:
            if isinstance(a, dict):
                parts.append(a.get("intent") or a.get("type") or "?")
            else:
                parts.append(str(a))
        headline = Text(" · ".join(parts), style=f"bold {COL_WATCH}")
        glyph, g_col = _glyph_for("WATCH")
    elif n_r == 0 and n_rcm == 0:
        headline = Text("quiet", style=f"bold {COL_HEADLINE}")
        glyph, g_col = _glyph_for("OK")
    else:
        headline = Text("no alerts", style=f"bold {COL_HEADLINE}")
        glyph, g_col = _glyph_for("OK")

    ctx = Text(f"{n_r} radios · {n_rcm} rcm", style=COL_DIM)

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("Radio", style=COL_LABEL),
        headline,
        ctx,
    )


def _add_rag_row(tbl: Table, rag_text: str) -> None:
    if not rag_text:
        _idle_row(
            tbl,
            "RAG",
            "triggers on compound change, SC >30%, or FIA warning/penalty",
        )
        return

    preview = rag_text.strip().split("\n", 1)[0][:60]
    glyph, g_col = _glyph_for("OK")
    headline = Text("regulation loaded", style=f"bold {COL_HEADLINE}")
    ctx = Text(preview or "—", style=COL_DIM)

    tbl.add_row(
        Text(glyph, style=g_col),
        Text("RAG", style=COL_LABEL),
        headline,
        ctx,
    )


def _plan_row(
    tbl: Table,
    label: str,
    headline: Text,
    context: Text,
    status: str = "IDLE",
) -> None:
    glyph, g_col = _glyph_for(status)
    tbl.add_row(
        Text(glyph, style=g_col),
        Text(label, style=COL_LABEL),
        headline,
        context,
    )


def _build_plan_table(strategy_rec) -> Table | None:
    if strategy_rec is None:
        return None

    pit_lap = getattr(strategy_rec, "pit_lap_target", None)
    cmpd = getattr(strategy_rec, "compound_next", None)
    ucut_t = getattr(strategy_rec, "undercut_target", None)
    pm = getattr(strategy_rec, "pace_mode", None)
    tgt_lt = getattr(strategy_rec, "target_lap_time_s", None)
    rp = getattr(strategy_rec, "risk_posture", None)
    cont = getattr(strategy_rec, "contingencies", []) or []
    risks = getattr(strategy_rec, "key_risks", []) or []
    stint_end = getattr(strategy_rec, "expected_stint_end", None)

    pm_populated = bool(pm) and pm != "NEUTRAL"
    rp_populated = bool(rp) and rp != "BALANCED"

    has_plan = any(
        [
            pit_lap is not None,
            cmpd,
            ucut_t,
            pm_populated,
            tgt_lt is not None,
            rp_populated,
            cont,
            risks,
            stint_end is not None,
        ]
    )
    if not has_plan:
        return None

    tbl = _mini_grid()

    if pit_lap is not None or cmpd or ucut_t:
        headline = Text()
        if pit_lap is not None:
            headline.append(f"lap {pit_lap}", style=f"bold {COL_HEADLINE}")
        if cmpd:
            if pit_lap is not None:
                headline.append("  ", style=COL_DIM)
            headline.append(f"→ {cmpd}", style=f"bold {COL_WATCH}")
        ctx = Text()
        if ucut_t:
            ctx.append(f"undercut {ucut_t}", style=COL_WATCH)
        _plan_row(tbl, "Pit plan", headline, ctx, status="WATCH")

    if pm_populated or tgt_lt is not None:
        pm_status = {
            "PUSH": "ALERT",
            "MANAGE": "WATCH",
            "LIFT_AND_COAST": "WATCH",
        }.get(pm or "", "IDLE")
        _, pm_col = _glyph_for(pm_status)
        headline = Text(pm or "—", style=f"bold {pm_col}")
        ctx = Text()
        if tgt_lt is not None:
            ctx.append(f"target {tgt_lt:.3f}s", style=COL_DIM)
        _plan_row(tbl, "Pace mode", headline, ctx, status=pm_status)

    if rp_populated:
        rp_status = {
            "AGGRESSIVE": "ALERT",
            "DEFENSIVE": "WATCH",
        }.get(rp or "", "IDLE")
        _, rp_col = _glyph_for(rp_status)
        _plan_row(
            tbl,
            "Risk",
            Text(rp, style=f"bold {rp_col}"),
            Text(""),
            status=rp_status,
        )

    if stint_end is not None:
        _plan_row(
            tbl,
            "Stint end",
            Text(f"lap {stint_end}", style=f"bold {COL_HEADLINE}"),
            Text(""),
            status="IDLE",
        )

    if cont:

        def _unpack(c):
            if isinstance(c, dict):
                return (
                    c.get("trigger", "?"),
                    c.get("switch_to", "?"),
                    c.get("priority", ""),
                )
            return (
                getattr(c, "trigger", "?"),
                getattr(c, "switch_to", "?"),
                getattr(c, "priority", ""),
            )

        trig, sw, pr = _unpack(cont[0])
        pr_status = {"HIGH": "ALERT", "MEDIUM": "WATCH", "LOW": "IDLE"}.get(str(pr), "IDLE")
        _, pr_col = _glyph_for(pr_status)
        headline = Text()
        headline.append("if ", style=COL_DIM)
        headline.append(f"{str(trig)[:28]}", style=COL_HEADLINE)
        headline.append(" → ", style=COL_DIM)
        headline.append(str(sw), style=f"bold {pr_col}")

        ctx = Text()
        if len(cont) > 1:
            extra = []
            for c in cont[1:3]:
                _, sw_i, _ = _unpack(c)
                extra.append(str(sw_i))
            ctx.append(f"+{len(cont) - 1} more → {', '.join(extra)}", style=COL_DIM)

        _plan_row(tbl, "Branch", headline, ctx, status=pr_status)

    if risks:
        first = str(risks[0])[:48]
        headline = Text(first, style=f"bold {COL_WATCH}")
        ctx = Text()
        if len(risks) > 1:
            ctx.append(f"+{len(risks) - 1} more", style=COL_DIM)
        _plan_row(tbl, "Risks", headline, ctx, status="WATCH")

    return tbl


def _compound_text(compound: str, allocation: Mapping[str, str]) -> Text:
    compound = compound.upper()
    cx = allocation.get(compound)
    label = f"{compound[:3]}/{cx}" if cx else compound[:4]
    return Text(label, style=_COMPOUND_STYLE.get(compound, ""))


def _rival_text(rival: dict[str, Any]) -> str:
    position = rival.get("position", "?")
    compound = str(rival.get("compound", "?"))[:3]
    age = rival.get("tyre_life", "?")
    interval = rival.get("interval_to_driver_s")
    gap = f" {interval:+.1f}s" if interval is not None else ""
    return f"P{position} {compound}/{age}{gap}"


def _decision(result: StrategyRecommendation, *, no_llm: bool) -> Text:
    action = str(result.action)
    decision = Text(action, style=ACTION_STYLE.get(action.upper(), ""))
    if not no_llm and result.pace_mode and result.risk_posture:
        pace = _PM_SHORT.get(result.pace_mode, result.pace_mode[:4])
        risk = _RP_SHORT.get(result.risk_posture, result.risk_posture[:3])
        decision.append(f"·{pace}·{risk}", style="dim")
    return decision


def _plan(result: StrategyRecommendation) -> Text:
    if result.pit_lap_target is None:
        return Text("—", style="dim")
    plan = Text(f"→ L{result.pit_lap_target}", style="#60a5fa")
    if result.compound_next is not None:
        plan.append(f" {result.compound_next}")
        if result.undercut_target:
            plan.append(f" vs {result.undercut_target}", style="#f59e0b")
    return plan


def _history_values(
    outcome: LapOutcome, *, has_rival: bool, no_llm: bool, allocation: Mapping[str, str]
) -> list[str | Text]:
    telemetry = outcome.telemetry
    cells: list[str | Text] = [str(outcome.lap_num)]
    if telemetry is None:
        cells.extend(["—"] * (6 if has_rival else 5))
        cells.append(Text(f"[{outcome.status}]", style="dim"))
        return cells

    lap_time = telemetry.lap_time_s
    gap = telemetry.gap_ahead_s
    cells.extend(
        [
            _compound_text(telemetry.compound, allocation),
            str(telemetry.tyre_life),
            str(telemetry.position),
            f"{lap_time:.3f}" if outcome.status == "OK" and lap_time else "—",
            f"{gap:.2f}" if gap > 0 else "—",
        ]
    )
    if has_rival:
        rival = telemetry.rival
        cells.append(
            Text(_rival_text(rival), style="#f59e0b")
            if outcome.status == "OK" and rival
            else Text("—", style="dim")
        )

    if outcome.status == "ERROR":
        cells.extend([Text("[ERROR]", style="bold red"), *[""] * 6, Text(str(outcome.error)[:60])])
        return cells

    result = outcome.recommendation
    assert result is not None
    scores = result.scenario_scores
    formatted_scores = [
        _fmt_score(_score_float(scores.get(action, 0.0)) if isinstance(scores, dict) else None)
        for action in ("STAY_OUT", "PIT_NOW", "UNDERCUT", "OVERCUT")
    ]
    cells.extend(
        [
            _decision(result, no_llm=no_llm),
            _plan(result),
            f"{result.confidence:.2f}",
            *formatted_scores,
            _style_reasoning(result.reasoning[:200]),
        ]
    )
    return cells


class _LapDetail(Panel):
    """Fit the current panel without taking the spinner's terminal line."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        limit = options.size.height - 1
        if limit < 3:
            return

        segments = super().__rich_console__(console, options)
        lines = list(islice(Segment.split_lines(segments), limit + 1))
        if len(lines) > limit:
            yield from super().__rich_console__(console, options.update_height(limit))
            return

        for line in lines:
            yield from line
            yield Segment.line()


def _detail_panel(
    outcome: LapOutcome, telemetry: LapTelemetry, *, no_llm: bool, has_rival: bool
) -> Panel:
    outputs = outcome.agent_outputs
    result = outcome.recommendation
    assert outputs is not None and result is not None
    rag_text = outputs["regulation_context"] if no_llm else result.regulation_context
    agents = _mini_grid()
    # The PMV displays rich pit advice in the plan and the raw pit output offline.
    pit_output = outputs["pit_out"] if no_llm else None
    for agent_output, add_row in (
        (outputs["pace_out"], _add_pace_row),
        (outputs["tire_out"], _add_tire_row),
        (outputs["situation_out"], _add_situation_row),
        (outputs["radio_out"], _add_radio_row),
        (pit_output, _add_pit_row),
    ):
        add_row(agents, agent_output)
        _add_reasoning_continuation(agents, getattr(agent_output, "reasoning", None))
    _add_rag_row(agents, rag_text or "")

    items: list = [agents]
    plan = None if no_llm else _build_plan_table(result)
    if plan is not None:
        items.extend((Rule(style=COL_DIM, characters="·"), plan))

    rival = telemetry.rival
    if has_rival and rival is not None:
        color = _drv_color(rival["driver"]) if rival.get("driver") else "#f59e0b"
        items.append(Text.assemble(("  Rival  ", COL_DIM), (_rival_text(rival), color)))

    return _LapDetail(
        Group(*items),
        title=f"[bold {COL_HEADLINE}]Lap {outcome.lap_num}[/bold {COL_HEADLINE}]",
        title_align="center",
        border_style=COL_DIM,
        padding=(0, 1),
        expand=False,
    )


def print_race_header(
    console: Console,
    *,
    gp_name: str,
    driver: str,
    team: str,
    mode_label: str,
    lap_start: int,
    lap_end: int,
    total_laps: int,
    rival: str | None = None,
) -> None:
    """Print the race selection, effective mode and history legend."""
    info = Table.grid(padding=(0, 2), expand=False)
    info.add_column(style=COL_DIM, justify="right", min_width=7)
    info.add_column(justify="left", min_width=22)
    info.add_column(style=COL_DIM, justify="right", min_width=7)
    info.add_column(justify="left")

    driver_text = Text.assemble((driver, f"bold {_drv_color(driver)}"), (f"  {team}", "dim"))
    laps_text = Text.assemble(
        (f"{lap_start}–{lap_end}", COL_HEADLINE), (f"  / {total_laps} total", "dim")
    )
    info.add_row(
        "GP",
        Text(gp_name, style=f"bold {COL_HEADLINE}"),
        "Mode",
        Text(mode_label, style=COL_HEADLINE),
    )
    info.add_row("Driver", driver_text, "Laps", laps_text)
    if rival:
        rival_text = Text.assemble((rival, f"bold {_drv_color(rival)}"), ("  tracked", "dim"))
        info.add_row("Rival", rival_text, "", "")

    legend = Table.grid(padding=(0, 2), expand=False)
    legend.add_column(style=COL_DIM, justify="right", min_width=7)
    legend.add_column(justify="left")
    legend.add_row(
        "Actions",
        "[green]STAY_OUT[/green] · [red]PIT_NOW[/red] · "
        "[yellow]UNDERCUT[/yellow] · [yellow]OVERCUT[/yellow] · [cyan]ALERT[/cyan]",
    )
    legend.add_row(
        "Columns",
        "[dim]Decision = action·pace·risk  ·  Plan = pit target → compound  ·  "
        "Stay/Pit/Ucut/Ocut = MC scores  ·  Conf = LLM confidence[/dim]",
    )
    console.print(
        Panel(
            Group(info, Text(""), legend),
            title="[bold cyan]F1 StratLab[/bold cyan]",
            title_align="center",
            border_style="cyan",
            padding=(1, 2),
            expand=False,
        )
    )
    console.print()


class LapRenderer:
    """Own one live view and append lap results to terminal scrollback."""

    def __init__(
        self,
        console: Console,
        *,
        lap_end: int,
        has_rival: bool = False,
        no_llm: bool = False,
        tyre_allocation: Mapping[str, str] | None = None,
    ) -> None:
        self._lap_end = lap_end
        self._has_rival = has_rival
        self._no_llm = no_llm
        self._allocation = dict(tyre_allocation or {})
        self._detail: Panel | None = None
        self._spinner = Spinner("dots", style="dim cyan")
        self._live = Live(Text(""), console=console, refresh_per_second=4)

    def __enter__(self) -> LapRenderer:
        console = self._live.console
        console.print(_make_table(self._has_rival))
        console.print(Rule(style=COL_DIM))
        self._live.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._live.__exit__(exc_type, exc, traceback)

    def start_lap(self, lap_num: int) -> None:
        """Show progress before the lap loop calls inference."""
        message = f"  lap {lap_num} / {self._lap_end}  —  running agents…"
        self._spinner.update(text=Text(message, style="dim cyan"))
        frame = self._spinner if self._detail is None else Group(self._detail, self._spinner)
        self._live.update(frame, refresh=True)

    def _history_table(self, outcome: LapOutcome) -> Table:
        table = _make_table(self._has_rival, show_header=False)
        table.add_row(
            *_history_values(
                outcome,
                has_rival=self._has_rival,
                no_llm=self._no_llm,
                allocation=self._allocation,
            )
        )
        return table

    def render(self, outcome: LapOutcome) -> LapOutcome:
        """Append one history row and return the outcome to count in the summary."""
        detail = None
        memory_panel = None
        try:
            table = self._history_table(outcome)
            if outcome.status == "OK":
                telemetry = outcome.telemetry
                assert telemetry is not None
                detail = _detail_panel(
                    outcome, telemetry, no_llm=self._no_llm, has_rival=self._has_rival
                )
                if outcome.call_changed and outcome.prior_history is not None:
                    memory_panel = Panel(
                        Text(outcome.prior_history, style=COL_DIM),
                        title=(
                            "[dim]why this call changed - what the orchestrator "
                            "was told about its own previous calls[/dim]"
                        ),
                        title_align="left",
                        border_style=COL_DIM,
                        padding=(0, 1),
                        expand=False,
                    )
        except Exception as exc:
            if outcome.status != "OK":
                raise
            outcome = LapOutcome(
                outcome.lap_num,
                "ERROR",
                outcome.telemetry,
                elapsed_s=outcome.elapsed_s,
                error=exc,
            )
            table = self._history_table(outcome)

        console = self._live.console
        console.print(table)
        console.print()
        if outcome.status == "OK":
            self._detail = detail
            if memory_panel is not None:
                console.print(memory_panel)
                console.print()

        # An error retires the spinner while keeping the most recent valid panel.
        if outcome.status in ("OK", "ERROR"):
            self._live.update(self._detail if self._detail is not None else Text(""), refresh=True)
        return outcome
