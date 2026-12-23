"""Capture the protected Melbourne baseline in a fresh, offline Python process."""

import argparse
import hashlib
import io
import json
import math
import os
import platform
import random
import re
import shutil
import sys
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict, is_dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any
from unittest.mock import patch

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

PMV_SCRIPT = Path("scripts/run_simulation_cli.py")
PMV_SHA256 = "402ef4cfb5fe3c0b12d3d978a8f2345aba5b008a5df2a0b4f19ed3d8749d9e01"
PIT_CONFIG = Path("models/pit_prediction/model_config.json")
LAPS = [5, 6, 7]
SUMMARY_FIELDS = ("Status", "Positions", "Actions", "Agents", "Stint", "Timing")
MEMORY_TITLE_PREFIX = "why this call changed"
NETWORK_EVENTS = {
    "socket.connect",
    "socket.getaddrinfo",
    "socket.gethostbyaddr",
    "socket.gethostbyname",
    "socket.getnameinfo",
    "socket.sendto",
    "socket.sendmsg",
}
PROCESS_EVENTS = {"os.system", "os.posix_spawn", "subprocess.Popen"}


def install_network_guard() -> list[str]:
    """Block socket traffic and keep evidence even if the caller catches the error."""
    attempts: list[str] = []
    system_shell = str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/cmd.exe")
    version_probe = f'{system_shell} /c "ver"'.lower()

    def audit(event, args):
        if event == "subprocess.Popen":
            executable, argv, *_ = args
            # CPython and NumPy probe local OS/CPU metadata during imports.
            if (
                str(executable).lower() == system_shell.lower()
                and str(argv).lower() == version_probe
            ):
                return
            if argv in ("lscpu", ["lscpu"]):
                local_lscpu = shutil.which("lscpu")
                if local_lscpu is None:
                    raise FileNotFoundError("lscpu is unavailable")
                if local_lscpu == "/usr/bin/lscpu":
                    return
        if event in NETWORK_EVENTS or event in PROCESS_EVENTS:
            attempts.append(event)
            raise ConnectionError(f"Offline baseline blocked {event}")

    sys.addaudithook(audit)
    return attempts


def require_offline(attempts: list[str], clients: list[str]) -> None:
    """Reject blocked activity even after a successful return from the application."""
    if attempts or clients:
        raise RuntimeError(f"Blocked network attempts={attempts}, LLM constructions={clients}")


def input_files(source: Path, data: Path, raw: Path, featured: Path) -> dict[str, Path]:
    """Require the selected data root's configuration and race inputs before imports."""
    race = raw / "Melbourne"
    files = {
        "pmv": source / PMV_SCRIPT,
        "pit_config": data / PIT_CONFIG,
        "featured": featured,
        "tyre_allocation": data / "tire_compounds_by_race.json",
        **{
            f"Melbourne/{name}": race / name
            for name in (
                "laps.parquet",
                "weather.parquet",
                "intervals.parquet",
                "pitstops.parquet",
                "metadata.json",
            )
        },
    }
    for path in files.values():
        if not path.is_file():
            raise FileNotFoundError(f"Missing local baseline asset: {path}")
    if not (data / "models").is_dir():
        raise FileNotFoundError(f"Missing local baseline asset directory: {data / 'models'}")
    return files


def effective_melbourne_traversal(source: Path, fallback_seconds: float) -> dict:
    """Record the production lookup and reject a missing or generic traversal."""
    from src.agents import position_projection
    from src.f1_strat_manager.data_cache import get_data_root

    projection_source = Path(position_projection.__file__).resolve()
    if projection_source != source / "src/agents/position_projection.py":
        raise RuntimeError(f"Unexpected position projection source: {projection_source}")
    config = get_data_root() / PIT_CONFIG
    # Before #1492 the loader always read the checkout's own data directory.
    legacy_config = source / "data" / PIT_CONFIG
    if not hasattr(position_projection, "_read_traversal_table") and (
        not legacy_config.is_file() or not config.samefile(legacy_config)
    ):
        raise RuntimeError("Legacy projection requires the checkout's own pit configuration")
    seconds = position_projection.traversal_seconds("Melbourne")
    if seconds is None or not math.isfinite(seconds) or seconds <= 0 or seconds == fallback_seconds:
        raise RuntimeError(
            f"Melbourne requires a circuit-specific pit traversal from {config}. "
            f"Lookup returned {seconds!r} with a {fallback_seconds}s generic fallback."
        )
    return {"config": str(config), "seconds": seconds}


def file_hash(path: Path) -> str:
    """Hash a local input without loading its contents into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree_hash(paths: list[Path], root: Path) -> dict:
    """Fingerprint a sorted manifest of local input paths and SHA-256 values."""
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(f"{path.relative_to(root).as_posix()}\t{file_hash(path)}\n".encode())
    return {"files": len(paths), "sha256": digest.hexdigest()}


def encode_output(value):
    """Preserve the fields of the typed engine outputs in JSON."""
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "tolist"):
        return value.tolist()
    raise TypeError(f"Unserializable engine output: {type(value).__name__}")


def visible_text(cell: Any) -> str:
    """Read a Rich text cell before wrapping or overflow can hide its content."""
    if isinstance(cell, Text):
        return cell.plain
    if isinstance(cell, str):
        return Text.from_markup(cell).plain
    raise RuntimeError(f"Expected a text renderable, got {type(cell).__name__}")


def table_rows(table: Table) -> list[list[str]]:
    """Capture complete Rich cells in row order before terminal layout."""
    return [
        [visible_text(cell) for cell in row]
        for row in zip(*(column.cells for column in table.columns), strict=True)
    ]


class BaselineConsole(Console):
    """Observe history and panels at the print boundary while rendering normally."""

    def __init__(self, *, width: int = 200, height: int = 50) -> None:
        super().__init__(
            file=io.StringIO(),
            width=width,
            height=height,
            no_color=True,
            force_terminal=True,
            force_interactive=True,
        )
        self._capture_height = height
        self.headers: list[list[str]] = []
        self.history_columns: list[list[str]] = []
        self.history_widths: list[list[int | None]] = []
        self.history_padding: list[tuple[int, int]] = []
        self.ordered_rows: list[list[str]] = []
        self.history_chunks: list[str] = []
        self.rendered_header = ""
        self.rows: list[dict[str, str]] = []
        self.detail: list[dict] = []
        self.memory_panels: list[dict] = []
        self.header_panels: list[dict] = []
        self.summary: dict[str, str] = {}
        self.digest = ""
        self.rendered_digest = ""

    def print(self, *objects: Any, **kwargs: Any) -> None:
        """Snapshot relevant renderables before handing them to the terminal."""
        start = self.file.tell()
        history_tables = []
        summary_panel = False
        for obj in objects:
            if isinstance(obj, Table):
                self._capture_history(obj)
                if obj.columns and visible_text(obj.columns[0].header) == "Lap":
                    history_tables.append(obj)
            elif isinstance(obj, Panel) and obj.title is not None:
                self._capture_printed_panel(obj)
                summary_panel = summary_panel or visible_text(obj.title) == "Run complete"
        super().print(*objects, **kwargs)
        rendered = self.file.getvalue()[start:]
        for table in history_tables:
            if table.show_header:
                self.rendered_header = rendered
            else:
                self.history_chunks.append(rendered)
        if summary_panel:
            self.rendered_digest = rendered

    def _render_panel(self, panel: Panel) -> str:
        rendered = io.StringIO()
        console = Console(
            file=rendered,
            width=self.width,
            height=self._capture_height,
            no_color=True,
            force_terminal=False,
        )
        console.print(panel)
        return rendered.getvalue().rstrip()

    def _capture_history(self, table: Table) -> None:
        columns = [visible_text(column.header) for column in table.columns]
        if not columns or columns[0] != "Lap":
            return
        if len(set(columns)) != len(columns):
            raise RuntimeError(f"Duplicate PMV history columns: {columns}")
        self.history_columns.append(columns)
        self.history_widths.append([column.width for column in table.columns])
        self.history_padding.append(table.padding)
        if table.show_header:
            self.headers.append(columns)
        for row in table_rows(table):
            self.ordered_rows.append(row)
            self.rows.append(dict(zip(columns, row, strict=True)))

    def _capture_printed_panel(self, panel: Panel) -> None:
        title = visible_text(panel.title)
        if title == "Run complete":
            if self.digest or not isinstance(panel.renderable, Table):
                raise RuntimeError("Expected one PMV summary table")
            fields = table_rows(panel.renderable)
            field_names = tuple(row[0] for row in fields)
            if field_names != SUMMARY_FIELDS or any(len(row) != 2 for row in fields):
                raise RuntimeError(f"Unexpected PMV summary fields: {fields}")
            self.summary = dict(fields)
            self.digest = self._render_panel(panel)
        elif title == "F1 StratLab":
            self.header_panels.append({"title": title, "text": self._render_panel(panel)})
        elif title.startswith(MEMORY_TITLE_PREFIX):
            self.memory_panels.append(
                {
                    "lap": int(self.rows[-1]["Lap"]) if self.rows else None,
                    "title": title,
                    "body": visible_text(panel.renderable),
                    "text": self._render_panel(panel),
                }
            )

    def record_detail(self, lap: int, panel: Panel) -> None:
        """Save the complete detail panel separately from Live's cropped frame."""
        self.detail.append(
            {"lap": lap, "title": visible_text(panel.title), "text": self._render_panel(panel)}
        )

    def normalized(self) -> dict:
        """Keep all content fields while masking execution durations in the digest."""
        return {
            "header": self.headers[0].copy(),
            "history_columns": [columns.copy() for columns in self.history_columns],
            "history_widths": [widths.copy() for widths in self.history_widths],
            "history_padding": self.history_padding.copy(),
            "ordered_rows": [row.copy() for row in self.ordered_rows],
            "rendered_rows": [
                _rendered_table_cells(
                    rendered,
                    row["Lap"],
                    self.history_widths[index + 1],
                    self.history_padding[index + 1],
                )
                for index, (row, rendered) in enumerate(
                    zip(self.rows, self.history_chunks, strict=True)
                )
            ],
            "rendered_header": normalize_display(self.rendered_header),
            "header_panels": [
                {**panel, "text": normalize_display(panel["text"])} for panel in self.header_panels
            ],
            "rows": [row.copy() for row in self.rows],
            "detail": [normalize_display(panel["text"]) for panel in self.detail],
            "memory": [
                {**panel, "text": normalize_display(panel["text"])} for panel in self.memory_panels
            ],
            "digest": normalize_summary(self.summary),
            "rendered_digest": normalize_summary(_rendered_summary_fields(self.rendered_digest)),
        }


def capture(args, attempts: list[str], clients: list[str]) -> dict:
    """Run the actual PMV entry point and capture engine and terminal evidence."""
    pmv_path = args.source_root / PMV_SCRIPT
    pmv_hash = file_hash(pmv_path)
    if pmv_hash != PMV_SHA256:
        raise RuntimeError(f"Unexpected protected PMV SHA-256: {pmv_hash}")

    import langchain_openai
    import numpy as np
    import openai
    import torch

    client_patches = ExitStack()
    for client_name, client_class in (
        ("ChatOpenAI", langchain_openai.ChatOpenAI),
        ("OpenAI", openai.OpenAI),
        ("AsyncOpenAI", openai.AsyncOpenAI),
    ):

        def reject_client(*_args, _name=client_name, **_kwargs):
            clients.append(_name)
            raise RuntimeError(f"LLM client construction blocked: {_name}")

        client_patches.enter_context(patch.object(client_class, "__init__", reject_client))
    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    if torch.cuda.is_available():
        raise RuntimeError("The offline baseline requires CPU inference")

    from src.agents.strategy_orchestrator import DEFAULT_PIT_TRAVERSAL_S
    from src.strategy.inference import engine, no_llm

    traversal = effective_melbourne_traversal(args.source_root, DEFAULT_PIT_TRAVERSAL_S)
    calls = []
    race_contexts = []
    real_run_lap = engine.run_lap
    real_race_context = engine.race_context_from_lap_state
    real_offline_race_context = no_llm.race_context_from_lap_state

    def capture_race_context(lap_state, race_state=None):
        context = real_race_context(lap_state, race_state)
        race_contexts.append(
            {
                "lap": (lap_state or {}).get("lap_number"),
                "gp_name": context.get("gp_name"),
                "traversal_s": (context.get("pit_context") or {}).get("traversal_s"),
            }
        )
        return context

    engine.race_context_from_lap_state = capture_race_context
    no_llm.race_context_from_lap_state = capture_race_context

    def capture_lap(state, *positional, **kwargs):
        memory = kwargs["memory"]
        call = {"lap": state.lap, "profile": kwargs["profile"], "history": memory.block()}
        lap_state = positional[1]
        driver = (lap_state or {}).get("driver") or {}
        call["row_data"] = {
            "lap_time_s": driver.get("lap_time_s"),
            "position": driver.get("position"),
            "compound": driver.get("compound"),
            "tyre_life": driver.get("tyre_life"),
        }
        calls.append(call)
        decision, outputs, timings = real_run_lap(state, *positional, **kwargs)
        call.update(decision=decision, outputs=outputs, stages=sorted(timings))
        return decision, outputs, timings

    engine.run_lap = capture_lap
    from scripts import run_simulation_cli as pmv

    if Path(pmv.__file__).resolve() != pmv_path:
        raise RuntimeError(f"Unexpected PMV source: {pmv.__file__}")
    if pmv.run_lap is not capture_lap:
        raise RuntimeError("PMV did not bind the instrumented engine")
    terminal = BaselineConsole()
    pmv.console = terminal

    rival_panels = []
    real_panel = pmv._make_inference_panel

    def capture_panel(*positional, **kwargs):
        panel = real_panel(*positional, **kwargs)
        terminal.record_detail(kwargs["lap_num"], panel)
        rival_panels.append(
            {
                "lap": kwargs["lap_num"],
                "data": kwargs.get("rival_data"),
            }
        )
        return panel

    pmv._make_inference_panel = capture_panel
    cli_args = [
        "Melbourne",
        "NOR",
        "McLaren",
        "--year",
        "2025",
        "--laps",
        "5-7",
        "--interval",
        "0",
        "--no-first-run",
        "--no-real-radios",
        "--radio-every",
        "0",
        "--raw-dir",
        str(args.raw_dir),
        "--featured",
        str(args.featured),
        "--no-llm",
    ]
    if args.rival:
        cli_args.extend(["--rival", args.rival])
    sys.argv = [str(pmv_path), *cli_args]
    try:
        pmv.main()
        from src.agents.radio_agent import CFG

        # PMV prewarm is best-effort. Re-read the property to expose any hidden
        # missing model or cache error even when all laps have silent radios.
        if CFG._pipeline is None:
            _ = CFG.pipeline
    finally:
        engine.run_lap = real_run_lap
        engine.race_context_from_lap_state = real_race_context
        no_llm.race_context_from_lap_state = real_offline_race_context
        pmv._make_inference_panel = real_panel
        client_patches.close()
        require_offline(attempts, clients)

    check_baseline(
        calls=calls,
        headers=terminal.headers,
        history_columns=terminal.history_columns,
        history_widths=terminal.history_widths,
        history_padding=terminal.history_padding,
        history_chunks=terminal.history_chunks,
        rendered_header=terminal.rendered_header,
        rows=terminal.rows,
        rendered_digest=terminal.rendered_digest,
        rendered_output=terminal.file.getvalue(),
        detail=terminal.detail,
        summary=terminal.summary,
        memory_panels=terminal.memory_panels,
        rival=args.rival,
        race_contexts=race_contexts,
        rival_panels=rival_panels,
        expected_traversal=traversal["seconds"],
    )
    return {
        "source_root": str(args.source_root),
        "data_root": str(args.data_root),
        "melbourne_traversal": traversal,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "device": "cpu",
            "seed": 42,
            "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
            "terminal": [200, 50],
            "versions": {
                name: version(name)
                for name in (
                    "pandas",
                    "numpy",
                    "pyarrow",
                    "torch",
                    "rich",
                    "transformers",
                    "xgboost",
                )
            },
        },
        "argv": cli_args,
        "calls": calls,
        "race_contexts": race_contexts,
        "rival_panels": rival_panels,
        "header": terminal.headers[0],
        "history_columns": terminal.history_columns,
        "history_widths": terminal.history_widths,
        "history_padding": terminal.history_padding,
        "ordered_rows": terminal.ordered_rows,
        "header_panels": terminal.header_panels,
        "rows": terminal.rows,
        "history_chunks": terminal.history_chunks,
        "rendered_header": normalize_display(terminal.rendered_header),
        "detail": terminal.detail,
        "memory_panels": terminal.memory_panels,
        "counters": {key: terminal.summary[key] for key in ("Actions", "Agents")},
        "summary": terminal.summary,
        "digest": terminal.digest,
        "terminal_flags": {
            "is_terminal": terminal.is_terminal,
            "is_interactive": terminal.is_interactive,
            "width": terminal.width,
            "height": terminal.height,
        },
        "normalized_terminal": terminal.normalized(),
        "exit_status": 0,
        "llm_clients": len(clients),
        "network_attempts": len(attempts),
    }


def decision_action(call: dict) -> str:
    """Return the recommendation action in the live object or its serialized form."""
    decision = call.get("decision")
    action = (
        decision.get("action") if isinstance(decision, dict) else getattr(decision, "action", None)
    )
    return str(getattr(action, "value", action) or "").strip()


def normalize_display(value: str) -> list[str]:
    """Keep rendered panel content without ANSI control sequences or box padding."""
    ansi = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
    lines = []
    for line in value.splitlines():
        line = ansi.sub("", line).strip()
        if line.startswith("│") and line.endswith("│"):
            line = line[1:-1].strip()
        elif line.startswith(("╭", "┌", "╰", "└")) and line.endswith(("╮", "┐", "╯", "┘")):
            line = line[1:-1].strip("─").strip()
        if line:
            lines.append(line)
    return lines


def _rendered_table_cells(
    rendered: str,
    first_cell: str,
    widths: list[int | None],
    padding: tuple[int, int],
) -> list[str] | None:
    """Read visible Rich table cells from one emitted line, preserving order."""
    ansi = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
    for line in ansi.sub("", rendered).splitlines():
        if "│" in line:
            cells = [cell.strip() for cell in line.strip().split("│")[1:-1]]
        else:
            cells = []
            offset = 0
            for width in widths:
                if width is None:
                    cells.append(line[offset:].strip())
                    break
                span = width + 2 * padding[1]
                cells.append(line[offset : offset + span].strip())
                offset += span
        if cells and cells[0] == first_cell:
            return cells
    return None


def check_rendered_history(
    *,
    headers: list[list[str]],
    history_columns: list[list[str]],
    history_widths: list[list[int | None]],
    history_padding: list[tuple[int, int]],
    rows: list[dict[str, str]],
    history_chunks: list[str],
    rendered_header: str,
) -> None:
    """Require emitted headers and row cells to retain their actual column order."""
    if len(headers) != 1:
        raise RuntimeError(f"Expected one visible history header, got {headers}")
    expected_columns = headers[0]
    if history_columns != [expected_columns] * (len(rows) + 1):
        raise RuntimeError(f"History table columns changed between rows: {history_columns}")
    if len(history_widths) != len(history_columns) or len(history_padding) != len(history_columns):
        raise RuntimeError("The history table render layout was not captured for every print")
    visible_header = _rendered_table_cells(
        rendered_header, "Lap", history_widths[0], history_padding[0]
    )
    if visible_header != expected_columns:
        raise RuntimeError(
            f"Visible history header expected {expected_columns}, got {visible_header}"
        )
    if len(history_chunks) != len(rows):
        raise RuntimeError(
            f"Expected one rendered history chunk per row, got {len(history_chunks)}"
        )
    for index, (row, rendered) in enumerate(zip(rows, history_chunks, strict=True), start=1):
        lap = row["Lap"]
        cells = _rendered_table_cells(rendered, lap, history_widths[index], history_padding[index])
        if cells is None or len(cells) != len(expected_columns):
            raise RuntimeError(f"Lap {lap} is missing from its rendered history row")
        time_index = expected_columns.index("Lap (s)")
        decision_index = expected_columns.index("Decision")
        if cells[time_index] != row.get("Lap (s)") or cells[decision_index] != row.get("Decision"):
            raise RuntimeError(f"Lap {lap} visible cells have wrong order or values: {cells}")


def check_visible_summary(
    summary: dict[str, str], rendered_digest: str, rendered_output: str
) -> None:
    """Reject summaries or diagnostics missing from the text Rich actually emitted."""
    if tuple(summary) != SUMMARY_FIELDS or any(not value for value in summary.values()):
        raise RuntimeError(f"Incomplete summary fields: {summary}")
    actual = _rendered_summary_fields(rendered_digest)
    expected = {field: " ".join(summary[field].split()) for field in SUMMARY_FIELDS}
    if actual != expected:
        raise RuntimeError(f"The emitted summary rows differ from captured fields: {actual}")
    ansi = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
    visible = ansi.sub("", rendered_digest)
    if "Run complete" not in visible:
        raise RuntimeError("The emitted final summary panel is missing")
    output = ansi.sub("", rendered_output)
    if re.search(
        r"\[ERROR\]|Traceback|RuntimeError:|ValueError:|TypeError:|AssertionError:",
        output,
    ):
        raise RuntimeError("The successful baseline emitted an error diagnostic")


def _rendered_summary_fields(rendered: str) -> dict[str, str]:
    """Read summary label/value pairs from their emitted Rich panel rows."""
    ansi = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
    fields = {}
    for line in ansi.sub("", rendered).splitlines():
        stripped = line.strip()
        if not stripped.startswith("│") or not stripped.endswith("│"):
            continue
        content = stripped[1:-1].strip()
        for field in SUMMARY_FIELDS:
            match = re.match(rf"^{re.escape(field)}\s{{2,}}(.+)$", content)
            if match:
                fields[field] = " ".join(match[1].split())
                break
    return fields


def normalize_summary(summary: dict[str, str]) -> dict[str, str]:
    """Mask measured execution time in its own cell without changing race times."""
    timing = re.sub(
        r"^(wallclock +)\d+(?:\.\d+)?s( +avg/lap +)\d+(?:\.\d+)?s(?=\s|$)",
        r"\1<elapsed>\2<elapsed>",
        summary["Timing"],
    )
    return {**summary, "Timing": timing}


def check_history(
    calls: list[dict],
    rows: list[dict[str, str]],
    actions: list[str],
    expected_laps: list[int] = LAPS,
) -> None:
    """Require the expected action and measured time in their respective cells."""
    if [row.get("Lap") for row in rows] != [str(lap) for lap in expected_laps]:
        raise RuntimeError(
            f"Expected history rows for {expected_laps[0]}-{expected_laps[-1]}, got {rows}"
        )
    for call, row, action in zip(calls, rows, actions, strict=True):
        lap = call["lap"]
        row_action = row.get("Decision", "").split("·", 1)[0]
        if row_action != action:
            raise RuntimeError(f"Lap {lap} decision cell expected {action}, got {row_action!r}")
        lap_time = f"{float(call['row_data']['lap_time_s']):.3f}"
        displayed_time = row.get("Lap (s)")
        if displayed_time != lap_time:
            raise RuntimeError(f"Lap {lap} time cell expected {lap_time}, got {displayed_time!r}")


def check_rival(rows: list[dict], detail: list[dict], rival_panels: list[dict], rival: str) -> None:
    """Require complete rival values in the H2H cell and the corresponding panel."""
    if [panel["lap"] for panel in rival_panels] != LAPS:
        raise RuntimeError("Expected rival panel data for every H2H lap")
    for row, panel, observed in zip(rows, detail, rival_panels, strict=True):
        lap = panel["lap"]
        data = observed["data"] or {}
        if str(data.get("driver", "")).upper() != rival or data.get("position") is None:
            raise RuntimeError(f"Lap {lap} has no matching rival data: {data}")
        interval = data.get("interval_to_driver_s")
        gap = f" {interval:+.1f}s" if interval is not None else ""
        position = data["position"]
        compound = str(data["compound"])[:3]
        age = data["tyre_life"]
        expected = f"P{position} {compound}/{age}{gap}"
        displayed_rival = row.get("Rival")
        if displayed_rival != expected:
            raise RuntimeError(f"Lap {lap} rival cell expected {expected}, got {displayed_rival!r}")
        if f"Rival  {expected}" not in normalize_display(panel["text"]):
            raise RuntimeError(f"Lap {lap} detail panel is missing rival row {expected!r}")


def _output_value(outputs: dict, key: str):
    return outputs.get(key) if isinstance(outputs, dict) else getattr(outputs, key, None)


def check_summary(summary: dict[str, str], actions: list[str], calls: list[dict]) -> None:
    """Recompute displayed race statistics and agent counts from captured outcomes."""
    expected_status = f"All {len(calls)} lap(s) OK"
    if summary.get("Status") != expected_status:
        raise RuntimeError(
            f"PMV status expected {expected_status!r}, got {summary.get('Status')!r}"
        )
    counters: dict[str, int] = {}
    for token in summary.get("Actions", "").split():
        match = re.fullmatch(r"([A-Z_]+)·([1-9]\d*)", token)
        if match is None or match[1] in counters:
            raise RuntimeError(f"Invalid PMV action counter: {token!r}")
        counters[match[1]] = int(match[2])
    expected = dict(Counter(actions))
    if counters != expected:
        raise RuntimeError(f"Summary action counts expected {expected}, got {counters}")

    positions = [int(call["row_data"]["position"]) for call in calls]
    delta = positions[0] - positions[-1]
    delta_text = f"+{delta}" if delta > 0 else str(delta) if delta < 0 else "±0"
    expected_position = f"P{positions[0]} → P{positions[-1]}  {delta_text}"
    if summary.get("Positions") != expected_position:
        raise RuntimeError(
            f"Summary positions expected {expected_position!r}, got {summary.get('Positions')!r}"
        )

    compounds = [call["row_data"]["compound"] for call in calls]
    switches = sum(left != right for left, right in zip(compounds, compounds[1:]))
    final = calls[-1]["row_data"]
    expected_stint = (
        f"final {compounds[-1]}/{int(final['tyre_life'])}  compound switches {switches}"
    )
    if summary.get("Stint") != expected_stint:
        raise RuntimeError(
            f"Summary stint expected {expected_stint!r}, got {summary.get('Stint')!r}"
        )

    pit_calls = 0
    rag_calls = 0
    radio_alerts = 0
    lap_times = []
    for call in calls:
        outputs = call.get("outputs")
        if not isinstance(outputs, dict):
            raise RuntimeError(f"Lap {call['lap']} returned no agent outputs")
        pit_calls += _output_value(outputs, "pit_out") is not None
        rag_calls += bool(_output_value(outputs, "regulation_context"))
        radio = _output_value(outputs, "radio_out")
        radio_alerts += len(_output_value(radio, "alerts") or [])
        lap_times.append(float(call["row_data"]["lap_time_s"]))

    expected_agents = (pit_calls, rag_calls, radio_alerts)
    match = re.fullmatch(
        r"pit (\d+) +rag (\d+) +radio alerts (\d+) +radio src synthetic",
        " ".join(summary.get("Agents", "").split()),
    )
    if match is None or tuple(map(int, match.groups())) != expected_agents:
        raise RuntimeError(
            f"Summary agent counts expected {expected_agents}, got {summary.get('Agents')!r}"
        )

    best = f"{min(lap_times):.3f}s"
    worst = f"{max(lap_times):.3f}s"
    timing = summary.get("Timing", "")
    if f"best lap {best}" not in timing or f"worst lap {worst}" not in timing:
        raise RuntimeError(f"Summary race lap times expected {best}/{worst}, got {timing!r}")


def check_memory_panels(calls: list[dict], actions: list[str], panels: list[dict]) -> None:
    """Require every changed call to print its full pre-inference memory block."""
    expected = [
        (call["lap"], call["history"])
        for index, call in enumerate(calls[1:], start=1)
        if actions[index - 1] != actions[index] and call.get("history") is not None
    ]
    actual = [(panel["lap"], panel["body"]) for panel in panels]
    if actual != expected:
        raise RuntimeError(f"Changed-call memory expected {expected!r}, got {actual!r}")


def check_baseline(
    *,
    calls: list[dict],
    headers: list[list[str]],
    history_columns: list[list[str]],
    history_widths: list[list[int | None]],
    history_padding: list[tuple[int, int]],
    history_chunks: list[str],
    rendered_header: str,
    rows: list[dict[str, str]],
    rendered_digest: str,
    rendered_output: str,
    detail: list[dict],
    summary: dict[str, str],
    memory_panels: list[dict],
    rival: str | None,
    race_contexts: list[dict],
    rival_panels: list[dict],
    expected_traversal: float,
) -> None:
    """Require a complete three-lap run even when PMV main returns normally."""
    if [call["lap"] for call in calls if "decision" in call] != LAPS or len(calls) != len(LAPS):
        raise RuntimeError("Expected one successful PMV inference per lap on laps 5-7")
    actions = [decision_action(call) for call in calls]
    invalid_actions = {"", "?", "None", "ERROR", "DNF", "INCOMPLETE"}
    if invalid_actions.intersection(actions):
        raise RuntimeError(f"Expected a concrete strategy action on every lap, got {actions}")
    check_history(calls, rows, actions)
    if [panel["lap"] for panel in detail] != LAPS:
        raise RuntimeError("Expected one detail panel per lap on laps 5-7")
    for panel in detail:
        text = panel["text"]
        if panel["title"] != f"Lap {panel['lap']}" or "Pace" not in text:
            raise RuntimeError(f"Lap {panel['lap']} detail panel is empty or incomplete")
    if len(headers) != 1 or ("Rival" in headers[0]) != bool(rival):
        raise RuntimeError(f"Unexpected PMV history header: {headers}")
    if [context["lap"] for context in race_contexts] != LAPS:
        raise RuntimeError(f"Expected a race context for every inferred lap, got {race_contexts}")
    for context in race_contexts:
        if context["gp_name"] != "Melbourne" or not math.isclose(
            context["traversal_s"] or 0, expected_traversal, rel_tol=0, abs_tol=1e-9
        ):
            raise RuntimeError(f"Lap {context['lap']} used the wrong pit traversal: {context}")
    if rival:
        check_rival(rows, detail, rival_panels, rival)
    elif any(panel["data"] is not None for panel in rival_panels):
        raise RuntimeError("Single-driver baseline unexpectedly rendered rival data")
    check_summary(summary, actions, calls)
    check_visible_summary(summary, rendered_digest, rendered_output)
    check_memory_panels(calls, actions, memory_panels)
    check_rendered_history(
        headers=headers,
        history_columns=history_columns,
        history_widths=history_widths,
        history_padding=history_padding,
        rows=rows,
        history_chunks=history_chunks,
        rendered_header=rendered_header,
    )


def main() -> None:
    """Print a local JSON baseline to stdout without writing a run log."""
    attempts = install_network_guard()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root", type=Path, required=True, help="Checkout with PMV and assets"
    )
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--featured", type=Path, required=True)
    parser.add_argument("--rival", choices=["VER"])
    args = parser.parse_args()
    args.source_root = args.source_root.resolve()
    args.data_root = args.data_root.resolve()
    args.raw_dir = args.raw_dir.resolve()
    args.featured = args.featured.resolve()
    data = args.data_root
    os.environ.update(
        F1_STRAT_DATA_ROOT=str(data),
        F1_STRAT_OFFLINE="1",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_XET="1",
        TRANSFORMERS_OFFLINE="1",
        CUDA_VISIBLE_DEVICES="-1",
    )
    try:
        inputs = input_files(args.source_root, data, args.raw_dir, args.featured)
        os.chdir(args.source_root)
        sys.path.insert(0, str(args.source_root))
        result = capture(args, attempts, [])
        result["sha256"] = {name: file_hash(path) for name, path in inputs.items()}
        result["data_manifests"] = {
            "models": tree_hash([p for p in (data / "models").rglob("*") if p.is_file()], data),
            "year_raw": tree_hash(list((data / "raw/2025").glob("*/*.parquet")), data),
            "supporting_processed": tree_hash(
                [p for p in (data / "processed").rglob("*") if p.is_file()], data
            ),
        }
        from huggingface_hub.constants import HF_HUB_CACHE

        hub = Path(HF_HUB_CACHE)
        for model in ("roberta-base", "dbmdz--bert-large-cased-finetuned-conll03-english"):
            cache = hub / f"models--{model}"
            revision = (cache / "refs/main").read_text(encoding="utf-8").strip()
            snapshot = cache / "snapshots" / revision
            files = [p for p in snapshot.rglob("*") if p.is_file()]
            if not files:
                raise FileNotFoundError(f"Missing local model snapshot: {snapshot}")
            result["data_manifests"][model] = {"revision": revision, **tree_hash(files, snapshot)}
        print(json.dumps(result, default=encode_output, ensure_ascii=True))
    except (OSError, RuntimeError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
