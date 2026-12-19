"""Compare the protected runner and the opt-in CLI in fresh offline processes."""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import re
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pmv_baseline import (
    LAPS,
    PMV_SCRIPT,
    PMV_SHA256,
    BaselineConsole,
    check_baseline,
    check_rendered_history,
    check_visible_summary,
    decision_action,
    effective_melbourne_traversal,
    encode_output,
    file_hash,
    input_files,
    install_network_guard,
    normalize_display,
    pmv_source_hash,
    require_offline,
    tree_hash,
    visible_text,
)

CAPTURE_MARKER = "__PARITY_CAPTURE__"
RICH_ROLES = ("N26", "N27", "N29", "N31")
LONG_LAPS = list(range(1, 41))


def _arguments(profile: str, rival: str | None, data_root: Path, laps: str = "5-7") -> list[str]:
    arguments = [
        "Melbourne",
        "NOR",
        "McLaren",
        "--year",
        "2025",
        "--laps",
        laps,
        "--interval",
        "0",
        "--no-first-run",
        "--no-real-radios",
        "--radio-every",
        "0",
        "--raw-dir",
        str(data_root / "raw" / "2025"),
        "--featured",
        str(data_root / "processed" / "laps_featured_2025.parquet"),
    ]
    if profile == "no-llm":
        arguments.append("--no-llm")
    else:
        arguments.extend(["--provider", "lmstudio"])
    if rival:
        arguments.extend(["--rival", rival])
    return arguments


def _live_frame(renderable: Any, terminal_height: int) -> dict:
    """Describe the bounded live panel and spinner, excluding history rows."""
    from rich.console import Console, Group
    from rich.panel import Panel
    from rich.spinner import Spinner
    from rich.table import Table

    children = list(renderable.renderables) if isinstance(renderable, Group) else [renderable]
    panel_titles = [
        visible_text(child.title)
        for child in children
        if isinstance(child, Panel) and child.title is not None
    ]
    panel_text = []
    for child in children:
        if isinstance(child, Panel):
            panel_stream = io.StringIO()
            Console(
                file=panel_stream,
                width=200,
                height=terminal_height,
                no_color=True,
                force_terminal=False,
            ).print(child)
            panel_text.append(panel_stream.getvalue().rstrip())
    spinner_text = [visible_text(child.text) for child in children if isinstance(child, Spinner)]
    history_table = any(
        isinstance(child, Table)
        and child.columns
        and visible_text(child.columns[0].header) == "Lap"
        for child in children
    )

    frame_text = io.StringIO()
    Console(
        file=frame_text,
        width=200,
        height=terminal_height,
        no_color=True,
        force_terminal=True,
        force_interactive=True,
    ).print(renderable)
    text = frame_text.getvalue()
    frame = {
        "panel_titles": panel_titles,
        "panel_text": panel_text,
        "spinner_text": spinner_text,
        "line_count": len(text.splitlines()),
        "history_table": history_table,
        "history_header": "Gap Fwd" in text or "Lap (s)" in text,
    }
    return frame


def _check_live_frames(
    frames: list[dict], successful_laps: list[int], details: list[dict], terminal_height: int
) -> None:
    if len(frames) != 2 * len(successful_laps):
        raise RuntimeError(
            f"Expected a start and completion update per lap, got {len(frames)} frames"
        )
    details_by_lap = {panel["lap"]: panel["text"] for panel in details}
    rendered_laps = []
    for frame in frames:
        if frame["line_count"] > terminal_height:
            raise RuntimeError(f"Live frame exceeded {terminal_height} rows: {frame}")
        if frame["history_table"] or frame["history_header"]:
            raise RuntimeError(
                f"Live refreshed the history table instead of the detail panel: {frame}"
            )
        if len(frame["panel_titles"]) > 1 or len(frame["panel_titles"]) != len(frame["panel_text"]):
            raise RuntimeError(f"Live panel content was not captured exactly once: {frame}")
        for title, text in zip(frame["panel_titles"], frame["panel_text"], strict=True):
            if not title.startswith("Lap "):
                raise RuntimeError(f"Unexpected Live panel title: {title}")
            lap = int(title.removeprefix("Lap "))
            if lap not in details_by_lap or normalize_display(text) != normalize_display(
                details_by_lap[lap]
            ):
                raise RuntimeError(f"Live frame content does not match lap {lap}: {frame}")
            rendered_laps.append(lap)
    if set(rendered_laps) != set(successful_laps):
        raise RuntimeError(f"Live frames did not render each successful lap: {rendered_laps}")
    for lap in successful_laps:
        progress = f"lap {lap} /".lower()
        if not any(progress in " ".join(frame["spinner_text"]).lower() for frame in frames):
            raise RuntimeError(f"The Live spinner never showed progress for lap {lap}")
    if successful_laps and frames[-1]["panel_titles"] != [f"Lap {successful_laps[-1]}"]:
        raise RuntimeError(f"The last Live frame is not the latest valid lap: {frames[-1]}")


def _check_long_capture(
    *,
    calls: list[dict],
    rows: list[dict[str, str]],
    headers: list[list[str]],
    history_columns: list[list[str]],
    history_widths: list[list[int | None]],
    history_padding: list[tuple[int, int]],
    history_chunks: list[str],
    rendered_header: str,
    details: list[dict],
    summary: dict[str, str],
    rendered_digest: str,
    rendered_output: str,
    memory_panels: list[dict],
    digest: str,
    race_contexts: list[dict],
    live_frames: list[dict],
    terminal_height: int,
    terminal_flags: dict[str, Any],
    expected_traversal: float,
) -> None:
    if [row.get("Lap") for row in rows] != [str(lap) for lap in LONG_LAPS]:
        raise RuntimeError("The long run did not retain every history row from lap 1 to 40")
    if len(headers) != 1:
        raise RuntimeError("The long run repeated or lost its history header")
    check_rendered_history(
        headers=headers,
        history_columns=history_columns,
        history_widths=history_widths,
        history_padding=history_padding,
        rows=rows,
        history_chunks=history_chunks,
        rendered_header=rendered_header,
    )
    check_visible_summary(summary, rendered_digest, rendered_output)
    if not terminal_flags.get("is_terminal") or not terminal_flags.get("is_interactive"):
        raise RuntimeError(
            f"The long run did not use interactive terminal rendering: {terminal_flags}"
        )
    if terminal_flags.get("height") != terminal_height:
        raise RuntimeError(f"The long run used the wrong terminal height: {terminal_flags}")
    calls_by_lap = {call["lap"]: call for call in calls}
    if len(calls_by_lap) != len(calls):
        raise RuntimeError("The long run ran inference more than once for a lap")
    actions = Counter()
    successful_laps = []
    errors = 0
    for row in rows:
        lap = int(row["Lap"])
        status = row.get("Decision", "")
        call = calls_by_lap.get(lap)
        if status in {"[DNF]", "[INCOMPLETE]"}:
            if call is not None:
                raise RuntimeError(f"Lap {lap} ran inference after {status}")
            if status == "[DNF]":
                actions["DNF"] += 1
            continue
        if call is None:
            raise RuntimeError(f"Lap {lap} has no captured inference: {row}")
        if status == "[ERROR]":
            errors += 1
            actions["ERROR"] += 1
            continue

        action = decision_action(call)
        row_action = status.split("·", 1)[0]
        if not action or row_action != action:
            raise RuntimeError(f"Lap {lap} decision cell expected {action}, got {status!r}")
        lap_time = f"{float(call['row_data']['lap_time_s']):.3f}"
        if row.get("Lap (s)") != lap_time:
            raise RuntimeError(
                f"Lap {lap} time cell expected {lap_time}, got {row.get('Lap (s)')!r}"
            )
        actions[action] += 1
        successful_laps.append(lap)

    if set(calls_by_lap) != {
        int(row["Lap"]) for row in rows if row["Decision"] not in {"[DNF]", "[INCOMPLETE]"}
    }:
        raise RuntimeError("The long run has inference calls that do not match its processed rows")
    if [panel["lap"] for panel in details] != successful_laps:
        raise RuntimeError("The long run lost or duplicated a valid detail panel")
    if memory_panels:
        raise RuntimeError("Offline long-run panels should not render LLM decision memory")

    expected_status = (
        f"All {len(calls)} lap(s) OK" if errors == 0 else f"{len(calls)} lap(s) · {errors} error(s)"
    )
    if summary.get("Status") != expected_status:
        raise RuntimeError(
            f"Long-run summary status expected {expected_status!r}, got {summary.get('Status')!r}"
        )
    if "Run complete" not in digest:
        raise RuntimeError("The long-run final digest is not readable")
    displayed_actions = {}
    for token in summary.get("Actions", "").split():
        match = re.fullmatch(r"([A-Z_]+)·([1-9]\d*)", token)
        if match is None or match[1] in displayed_actions:
            raise RuntimeError(f"Invalid long-run action counter: {token!r}")
        displayed_actions[match[1]] = int(match[2])
    if displayed_actions != dict(actions):
        raise RuntimeError(
            f"Long-run action counts expected {dict(actions)}, got {displayed_actions}"
        )
    for field in ("Positions", "Agents", "Stint", "Timing"):
        if not summary.get(field):
            raise RuntimeError(f"Long-run digest is missing the {field} field")
    if not race_contexts:
        raise RuntimeError("The long run did not capture any race contexts")
    for context in race_contexts:
        if context["gp_name"] != "Melbourne" or not math.isclose(
            context["traversal_s"] or 0, expected_traversal, rel_tol=0, abs_tol=1e-9
        ):
            raise RuntimeError(f"Lap {context['lap']} used the wrong pit traversal: {context}")
    _check_live_frames(live_frames, successful_laps, details, terminal_height)


def _fingerprint(source_root: Path, data_root: Path) -> dict:
    """Hash the current source and separate local model/data trees once per matrix."""
    inputs = input_files(
        source_root,
        data_root,
        data_root / "raw" / "2025",
        data_root / "processed" / "laps_featured_2025.parquet",
    )
    hashes = {name: file_hash(path) for name, path in inputs.items()}
    hashes["pmv"] = pmv_source_hash(inputs["pmv"])
    manifests = {
        "models": tree_hash(
            [path for path in (data_root / "models").rglob("*") if path.is_file()], data_root
        ),
        "year_raw": tree_hash(list((data_root / "raw/2025").glob("*/*.parquet")), data_root),
        "supporting_processed": tree_hash(
            [path for path in (data_root / "processed").rglob("*") if path.is_file()], data_root
        ),
    }

    from huggingface_hub.constants import HF_HUB_CACHE

    hub = Path(HF_HUB_CACHE)
    for model in ("roberta-base", "dbmdz--bert-large-cased-finetuned-conll03-english"):
        cache = hub / f"models--{model}"
        revision = (cache / "refs/main").read_text(encoding="utf-8").strip()
        snapshot = cache / "snapshots" / revision
        files = [path for path in snapshot.rglob("*") if path.is_file()]
        if not files:
            raise FileNotFoundError(f"Missing local model snapshot: {snapshot}")
        manifests[model] = {"revision": revision, **tree_hash(files, snapshot)}

    fingerprint = {"sha256": hashes, "data_manifests": manifests}
    return fingerprint


def _capture(args: argparse.Namespace) -> dict:
    if os.environ.get("PYTHONHASHSEED") != "42":
        raise RuntimeError("PYTHONHASHSEED must be set to 42 before the worker starts")

    attempts = install_network_guard()
    clients: list[str] = []
    client_patches = ExitStack()
    import langchain_openai
    import numpy as np
    import openai
    import torch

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
        raise RuntimeError("Parity capture requires CPU inference")

    source_root = args.source_root.resolve()
    candidate_root = args.candidate_root.resolve()
    data_root = args.data_root.resolve()
    raw_dir = data_root / "raw" / "2025"
    featured = data_root / "processed" / "laps_featured_2025.parquet"
    os.environ.update(
        F1_STRAT_DATA_ROOT=str(data_root),
        F1_STRAT_OFFLINE="1",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_XET="1",
        TRANSFORMERS_OFFLINE="1",
        CUDA_VISIBLE_DEVICES="-1",
    )
    input_files(source_root, data_root, raw_dir, featured)
    fingerprint_json = os.environ.get("F1_PARITY_FINGERPRINT_JSON")
    fingerprint = (
        json.loads(fingerprint_json) if fingerprint_json else _fingerprint(source_root, data_root)
    )
    if fingerprint["sha256"]["pmv"] != PMV_SHA256:
        raise RuntimeError("Protected PMV hash changed")

    if args.long_smoke and (
        args.profile != "no-llm" or args.rival is not None or args.laps != "1-40"
    ):
        raise ValueError("The short-terminal smoke must use no-LLM single-driver laps 1-40")
    cli_args = _arguments(args.profile, args.rival, data_root, args.laps)
    live_frames: list[dict] = []
    import rich.live as live_module

    original_live = live_module.Live

    class CaptureLive(original_live):
        def update(self, renderable, *positional, **kwargs):
            live_frames.append(_live_frame(renderable, args.terminal_height))
            return super().update(renderable, *positional, **kwargs)

    live_module.Live = CaptureLive
    candidate = None
    candidate_render = None
    parsed = None
    if args.runner == "candidate":
        sys.path.insert(0, str(candidate_root))
        from scripts import f1_sim
        from scripts.cli import simulate as candidate

        parsed = f1_sim.parse_and_validate(cli_args, prog="python -m scripts.cli.simulate")
        if source_root != candidate_root and "src" in sys.modules:
            raise RuntimeError("Shared source code loaded before selecting the asset checkout")
        sys.path.insert(0, str(source_root))
        from scripts.cli import render as candidate_render
    else:
        sys.path.insert(0, str(source_root))

    from src.agents.strategy_orchestrator import DEFAULT_PIT_TRAVERSAL_S
    from src.strategy.inference import engine, no_llm

    traversal = effective_melbourne_traversal(source_root, DEFAULT_PIT_TRAVERSAL_S)
    terminal = BaselineConsole(height=args.terminal_height)
    calls: list[dict] = []
    race_contexts: list[dict] = []
    rival_panels: list[dict] = []
    original_run_lap = engine.run_lap
    original_engine_context = engine.race_context_from_lap_state
    original_offline_context = no_llm.race_context_from_lap_state
    pmv = None
    original_pmv_panel = None
    original_pmv_prewarm = None
    original_candidate_panel = None
    original_candidate_prewarm = None
    rich_evidence = None
    prewarm_modes: list[str] = []

    def capture_context(lap_state, race_state=None):
        context = original_engine_context(lap_state, race_state)
        race_contexts.append(
            {
                "lap": (lap_state or {}).get("lap_number"),
                "gp_name": context.get("gp_name"),
                "traversal_s": (context.get("pit_context") or {}).get("traversal_s"),
            }
        )
        return context

    def capture_lap(state, *positional, **kwargs):
        memory = kwargs["memory"]
        lap_state = positional[1]
        driver = (lap_state or {}).get("driver") or {}
        call = {
            "lap": state.lap,
            "profile": kwargs["profile"],
            "history": memory.block(),
            "row_data": {
                "lap_time_s": driver.get("lap_time_s"),
                "position": driver.get("position"),
                "compound": driver.get("compound"),
                "tyre_life": driver.get("tyre_life"),
            },
        }
        calls.append(call)
        recommendation, outputs, timings = original_run_lap(state, *positional, **kwargs)
        call.update(decision=recommendation, outputs=outputs, stages=sorted(timings))
        return recommendation, outputs, timings

    engine.race_context_from_lap_state = capture_context
    no_llm.race_context_from_lap_state = capture_context
    engine.run_lap = capture_lap
    exit_status = 0
    try:
        with ExitStack() as patches:
            if args.profile == "rich":
                from rich_doubles import install_rich_doubles

                rich_evidence = patches.enter_context(install_rich_doubles())

            if args.runner == "pmv":
                from scripts import run_simulation_cli as pmv

                pmv_path = source_root / PMV_SCRIPT
                if Path(pmv.__file__).resolve() != pmv_path:
                    raise RuntimeError(f"Unexpected PMV source: {pmv.__file__}")
                pmv.console = terminal
                original_pmv_panel = pmv._make_inference_panel

                def capture_pmv_panel(*positional, **kwargs):
                    panel = original_pmv_panel(*positional, **kwargs)
                    terminal.record_detail(kwargs["lap_num"], panel)
                    rival_panels.append(
                        {"lap": kwargs["lap_num"], "data": kwargs.get("rival_data")}
                    )
                    return panel

                pmv._make_inference_panel = capture_pmv_panel
                original_pmv_prewarm = pmv._prewarm_agents

                # Rich responses are typed doubles; only the real offline prewarm needs local models.
                def capture_pmv_prewarm(no_llm: bool) -> None:
                    prewarm_modes.append("no-llm" if no_llm else "rich")
                    if no_llm:
                        original_pmv_prewarm(no_llm)

                pmv._prewarm_agents = capture_pmv_prewarm
                sys.argv = [str(pmv_path), *cli_args]
                pmv.main()
                if args.profile == "no-llm":
                    from src.agents.radio_agent import CFG

                    if CFG._pipeline is None:
                        _ = CFG.pipeline
            else:
                assert candidate is not None
                assert candidate_render is not None
                original_candidate_panel = candidate_render._detail_panel

                def capture_candidate_panel(outcome, telemetry, **kwargs):
                    panel = original_candidate_panel(outcome, telemetry, **kwargs)
                    terminal.record_detail(outcome.lap_num, panel)
                    rival_panels.append({"lap": outcome.lap_num, "data": telemetry.rival})
                    return panel

                candidate_render._detail_panel = capture_candidate_panel
                original_candidate_prewarm = candidate.prewarm_agents

                def capture_candidate_prewarm(mode) -> None:
                    prewarm_modes.append(mode.profile)
                    if mode.profile == "no-llm":
                        original_candidate_prewarm(mode)

                candidate.prewarm_agents = capture_candidate_prewarm
                assert parsed is not None
                exit_status = candidate.run_cli(parsed, terminal)
                if args.profile == "no-llm":
                    from src.agents.radio_agent import CFG

                    if CFG._pipeline is None:
                        _ = CFG.pipeline
    finally:
        engine.run_lap = original_run_lap
        engine.race_context_from_lap_state = original_engine_context
        no_llm.race_context_from_lap_state = original_offline_context
        if pmv is not None and original_pmv_panel is not None:
            pmv._make_inference_panel = original_pmv_panel
        if pmv is not None and original_pmv_prewarm is not None:
            pmv._prewarm_agents = original_pmv_prewarm
        if candidate_render is not None and original_candidate_panel is not None:
            candidate_render._detail_panel = original_candidate_panel
        if candidate is not None and original_candidate_prewarm is not None:
            candidate.prewarm_agents = original_candidate_prewarm
        if live_module is not None and original_live is not None:
            live_module.Live = original_live
        client_patches.close()
        require_offline(attempts, clients)

    if exit_status != 0:
        raise RuntimeError(f"Candidate returned exit status {exit_status}")
    if len(terminal.header_panels) != 1:
        raise RuntimeError(f"Expected one race header panel, got {len(terminal.header_panels)}")

    if args.long_smoke:
        _check_long_capture(
            calls=calls,
            rows=terminal.rows,
            headers=terminal.headers,
            history_columns=terminal.history_columns,
            history_widths=terminal.history_widths,
            history_padding=terminal.history_padding,
            history_chunks=terminal.history_chunks,
            rendered_header=terminal.rendered_header,
            details=terminal.detail,
            summary=terminal.summary,
            rendered_digest=terminal.rendered_digest,
            rendered_output=terminal.file.getvalue(),
            memory_panels=terminal.memory_panels,
            digest=terminal.digest,
            race_contexts=race_contexts,
            live_frames=live_frames,
            terminal_height=args.terminal_height,
            terminal_flags={
                "is_terminal": terminal.is_terminal,
                "is_interactive": terminal.is_interactive,
                "width": terminal.width,
                "height": terminal.height,
            },
            expected_traversal=traversal["seconds"],
        )
    else:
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
        _check_live_frames(live_frames, LAPS, terminal.detail, args.terminal_height)

    if rich_evidence is None:
        rich_calls = []
        rich_counts = {}
    else:
        expected_counts = Counter({(lap, role): 1 for lap in LAPS for role in RICH_ROLES})
        expected_counts[(6, "N28")] = 1
        expected_counts[(6, "N30")] = 1
        if rich_evidence.counts != expected_counts:
            raise RuntimeError(
                f"Rich role counts expected {expected_counts}, got {rich_evidence.counts}"
            )
        rich_calls = [
            {
                "lap": call.lap,
                "role": call.role,
                "output": call.output,
                "request": call.request,
            }
            for call in sorted(rich_evidence.calls, key=lambda item: (item.lap, item.role))
        ]
        rich_counts = {
            f"{lap}:{role}": count for (lap, role), count in sorted(rich_evidence.counts.items())
        }

    result = {
        "runner": args.runner,
        "profile": args.profile,
        "rival": args.rival,
        "laps": args.laps,
        "long_smoke": args.long_smoke,
        "argv": cli_args,
        "sha256": fingerprint["sha256"],
        "data_manifests": fingerprint["data_manifests"],
        "environment": {
            "python": sys.version.split()[0],
            "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
            "device": "cpu",
            "seed": 42,
        },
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
        "rendered_header": normalize_display(terminal.rendered_header),
        "detail": terminal.detail,
        "memory_panels": terminal.memory_panels,
        "summary": terminal.summary,
        "digest": terminal.digest,
        "normalized_terminal": terminal.normalized(),
        "terminal_flags": {
            "is_terminal": terminal.is_terminal,
            "is_interactive": terminal.is_interactive,
            "width": terminal.width,
            "height": terminal.height,
        },
        "prewarm_modes": prewarm_modes,
        "live_frames": live_frames,
        "rich_calls": rich_calls,
        "rich_counts": rich_counts,
        "rich_attempted_roles": (
            [] if rich_evidence is None else sorted(rich_evidence.attempted_roles)
        ),
        "rich_unexpected_calls": ([] if rich_evidence is None else rich_evidence.unexpected_calls),
        "exit_status": exit_status,
        "llm_clients": len(clients)
        + (len(rich_evidence.client_attempts) if rich_evidence is not None else 0),
        "network_attempts": len(attempts)
        + (len(rich_evidence.network_attempts) if rich_evidence is not None else 0),
    }
    return result


def _first_difference(left: Any, right: Any, path: str = "$") -> str | None:
    if type(left) is not type(right):
        return path
    if isinstance(left, dict):
        if left.keys() != right.keys():
            return f"{path}.keys"
        for key in left:
            difference = _first_difference(left[key], right[key], f"{path}.{key}")
            if difference:
                return difference
        return None
    if isinstance(left, list):
        if len(left) != len(right):
            return f"{path}.length"
        for index, (left_item, right_item) in enumerate(zip(left, right, strict=True)):
            difference = _first_difference(left_item, right_item, f"{path}[{index}]")
            if difference:
                return difference
        return None
    return None if left == right else path


class ParityMismatch(AssertionError):
    """Show the first observed difference between two simulation captures."""


def assert_parity(pmv: dict, candidate: dict) -> None:
    fields = (
        "profile",
        "rival",
        "laps",
        "long_smoke",
        "argv",
        "sha256",
        "data_manifests",
        "environment",
        "calls",
        "race_contexts",
        "rival_panels",
        "header",
        "history_columns",
        "history_widths",
        "history_padding",
        "ordered_rows",
        "rendered_header",
        "header_panels",
        "rows",
        "detail",
        "memory_panels",
        "normalized_terminal",
        "terminal_flags",
        "prewarm_modes",
        "live_frames",
        "rich_calls",
        "rich_counts",
        "rich_attempted_roles",
        "rich_unexpected_calls",
        "exit_status",
        "llm_clients",
        "network_attempts",
    )
    for field in fields:
        difference = _first_difference(pmv.get(field), candidate.get(field), field)
        if difference:
            raise ParityMismatch(f"{difference} differs between PMV and candidate")
    pmv_summary = {key: value for key, value in pmv["summary"].items() if key != "Timing"}
    candidate_summary = {
        key: value for key, value in candidate["summary"].items() if key != "Timing"
    }
    difference = _first_difference(pmv_summary, candidate_summary, "summary")
    if difference:
        raise ParityMismatch(f"{difference} differs between PMV and candidate")


def _run_worker(
    *,
    runner: str,
    profile: str,
    rival: str | None,
    source_root: Path,
    candidate_root: Path,
    data_root: Path,
    fingerprint: dict,
    laps: str = "5-7",
    terminal_height: int = 50,
    long_smoke: bool = False,
) -> dict:
    worker = Path(__file__).resolve()
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(worker),
        "--capture",
        "--runner",
        runner,
        "--profile",
        profile,
        "--source-root",
        str(source_root),
        "--candidate-root",
        str(candidate_root),
        "--data-root",
        str(data_root),
        "--laps",
        laps,
        "--terminal-height",
        str(terminal_height),
    ]
    if long_smoke:
        command.append("--long-smoke")
    if rival:
        command.extend(["--rival", rival])
    environment = {
        **os.environ,
        "PYTHONHASHSEED": "42",
        "F1_STRAT_DATA_ROOT": str(data_root),
        "F1_STRAT_OFFLINE": "1",
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_XET": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "CUDA_VISIBLE_DEVICES": "-1",
        "F1_PARITY_FINGERPRINT_JSON": json.dumps(fingerprint),
    }
    child = subprocess.run(
        command,
        cwd=candidate_root,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=240,
        check=False,
    )
    if child.returncode != 0:
        raise RuntimeError(
            f"{runner}/{profile}/{rival or 'single'} failed with {child.returncode}\n"
            f"stdout:\n{child.stdout}\nstderr:\n{child.stderr}"
        )
    marker = next(
        (
            line[len(CAPTURE_MARKER) :]
            for line in child.stdout.splitlines()
            if line.startswith(CAPTURE_MARKER)
        ),
        None,
    )
    if marker is None:
        raise RuntimeError(
            f"{runner}/{profile}/{rival or 'single'} returned no capture JSON\n"
            f"stdout:\n{child.stdout}\nstderr:\n{child.stderr}"
        )
    result = json.loads(marker)
    _verify_capture(result, profile, rival)
    return result


def _verify_capture(result: dict, profile: str, rival: str | None) -> None:
    if result["profile"] != profile or result["rival"] != rival:
        raise RuntimeError(f"Worker captured the wrong invocation: {result}")
    if result["environment"]["python_hash_seed"] != "42":
        raise RuntimeError("Worker did not set PYTHONHASHSEED before startup")
    flags = result["terminal_flags"]
    if not flags["is_terminal"] or not flags["is_interactive"]:
        raise RuntimeError(f"Worker did not use interactive terminal rendering: {flags}")
    if result["prewarm_modes"] != [profile]:
        raise RuntimeError(
            f"Worker prewarm mode expected {[profile]}, got {result['prewarm_modes']}"
        )
    if result["exit_status"] != 0 or result["llm_clients"] or result["network_attempts"]:
        raise RuntimeError(
            "Capture was not a clean offline run: "
            f"exit={result['exit_status']} clients={result['llm_clients']} "
            f"network={result['network_attempts']}"
        )
    if result["long_smoke"]:
        if [int(row["Lap"]) for row in result["rows"]] != LONG_LAPS:
            raise RuntimeError("The long-run worker did not capture every scrollback row")
        return
    if [call["lap"] for call in result["calls"]] != LAPS:
        raise RuntimeError(f"Worker did not capture one inference per lap: {result['calls']}")
    if [context["lap"] for context in result["race_contexts"]] != LAPS:
        raise RuntimeError(f"Worker did not capture every race context: {result['race_contexts']}")
    if profile == "rich":
        recorded = Counter(call["role"] for call in result["rich_calls"])
        attempted = Counter(result["rich_attempted_roles"])
        if attempted != recorded or result["rich_unexpected_calls"]:
            raise RuntimeError(
                f"Rich attempts do not match recorded calls: {attempted} vs {recorded}"
            )
    elif result["rich_attempted_roles"] or result["rich_unexpected_calls"]:
        raise RuntimeError("Offline capture unexpectedly ran provider-backed roles")


def run_matrix(
    source_root: Path, candidate_root: Path, data_root: Path, *, repeats: int = 2
) -> None:
    if repeats != 2:
        raise ValueError("The approved parity plan requires exactly two repetitions")
    fingerprint = _fingerprint(source_root, data_root)
    cases = (
        ("no-llm", None),
        ("no-llm", "VER"),
        ("rich", None),
        ("rich", "VER"),
    )
    comparisons = 0
    for profile, rival in cases:
        previous: dict[str, dict] = {}
        for repetition in range(repeats):
            pmv = _run_worker(
                runner="pmv",
                profile=profile,
                rival=rival,
                source_root=source_root,
                candidate_root=candidate_root,
                data_root=data_root,
                fingerprint=fingerprint,
            )
            candidate = _run_worker(
                runner="candidate",
                profile=profile,
                rival=rival,
                source_root=source_root,
                candidate_root=candidate_root,
                data_root=data_root,
                fingerprint=fingerprint,
            )
            assert_parity(pmv, candidate)
            if repetition:
                assert_parity(previous["pmv"], pmv)
                assert_parity(previous["candidate"], candidate)
            previous = {"pmv": pmv, "candidate": candidate}
            comparisons += 1
        label = "H2H" if rival else "single"
        print(f"PASS {profile} {label} across {repeats} fresh runs per path", flush=True)
    if _fingerprint(source_root, data_root) != fingerprint:
        raise RuntimeError("The data or model assets changed during the parity sweep")
    print(
        f"PASS {comparisons} PMV/candidate comparisons and {comparisons * 2} fresh captures",
        flush=True,
    )


def run_long_smoke(source_root: Path, candidate_root: Path, data_root: Path) -> None:
    """Run the real 1-40 offline window through both routes in a short Live region."""
    source_root = source_root.resolve()
    candidate_root = candidate_root.resolve()
    data_root = data_root.resolve()
    fingerprint = _fingerprint(source_root, data_root)
    captures = {}
    for runner in ("pmv", "candidate"):
        captures[runner] = _run_worker(
            runner=runner,
            profile="no-llm",
            rival=None,
            source_root=source_root,
            candidate_root=candidate_root,
            data_root=data_root,
            fingerprint=fingerprint,
            laps="1-40",
            terminal_height=20,
            long_smoke=True,
        )
        print(
            f"PASS {runner} laps 1-40, {len(captures[runner]['rows'])} scrollback rows, "
            f"{len(captures[runner]['live_frames'])} Live frames, "
            f"status={captures[runner]['summary']['Status']!r}, "
            f"actions={captures[runner]['summary']['Actions']!r}",
            flush=True,
        )
    assert_parity(captures["pmv"], captures["candidate"])
    if _fingerprint(source_root, data_root) != fingerprint:
        raise RuntimeError("The data or model assets changed during the long-run smoke")
    print("PASS PMV/candidate long-run parity and final digests", flush=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--runner", choices=("pmv", "candidate"))
    parser.add_argument("--profile", choices=("no-llm", "rich"))
    parser.add_argument("--rival", choices=("VER",))
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--laps", choices=("5-7", "1-40"), default="5-7")
    parser.add_argument("--terminal-height", type=int, default=50)
    parser.add_argument("--long-smoke", action="store_true")
    args = parser.parse_args(argv)
    if args.capture:
        if args.runner is None or args.profile is None:
            parser.error("--capture requires --runner and --profile")
        result = _capture(args)
        print(CAPTURE_MARKER + json.dumps(result, default=encode_output, ensure_ascii=True))
        return
    if args.long_smoke:
        run_long_smoke(args.source_root, args.candidate_root, args.data_root)
        return
    run_matrix(args.source_root, args.candidate_root, args.data_root, repeats=args.repeats)


if __name__ == "__main__":
    main()
