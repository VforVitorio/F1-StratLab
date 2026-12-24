"""Compose the opt-in strategy CLI path from a validated argument namespace."""

from __future__ import annotations

import hashlib
import os
import sys
import time
from argparse import Namespace
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from rich.console import Console

from scripts.cli.run_result import RunResult
from scripts.cli.setup_run import prewarm_agents, setup_run

_RESOURCE_FIELDS = (
    ("N25", "src.agents.pace_agent", "_default_pace_agent", None),
    ("N26", "src.agents.tire_agent", "_default_tire_agent", "_react_agent"),
    ("N27", "src.agents.race_situation_agent", "_default_situation_agent", "_react_agent"),
    ("N28", "src.agents.pit_strategy_agent", "_default_pit_agent", "_react_agent"),
    ("N29.pipeline", "src.agents.radio_agent", "CFG", "_pipeline"),
    ("N31", "src.agents.strategy_orchestrator", "_orchestrator_llm", None),
    ("N26.no-llm", "src.strategy.inference.no_llm", "_tire_agent", None),
    ("N27.no-llm", "src.strategy.inference.no_llm", "_situation_agent", None),
    ("RAG", "src.rag.retriever", "_cached_retriever", "_encoder"),
    ("N30.whisper", "src.nlp.radio_runner", "_WHISPER_SINGLETON", "_model"),
)
_previous_resource_ids: dict[str, int] = {}


def _cached_field(module_name: str, field: str) -> object | None:
    return getattr(sys.modules.get(module_name), field, None)


def _rag_chat_model(agent: object) -> object | None:
    # LangChain's compiled ReAct model node retains the original client in its closure.
    node = getattr(agent, "nodes", {}).get("model")
    func = getattr(getattr(node, "bound", None), "func", None)
    if func is not None and func.__closure__:
        for name, cell in zip(func.__code__.co_freevars, func.__closure__):
            if name == "model":
                return cell.cell_contents
    return None


def _resource_instance_ids() -> dict[str, int]:
    """Read identities of model resources that the current process already created."""
    current: dict[str, int] = {}
    for name, module_name, instance_name, nested_name in _RESOURCE_FIELDS:
        instance = _cached_field(module_name, instance_name)
        if instance is None:
            continue
        current[f"{name}.agent"] = id(instance)
        if nested_name is not None:
            resource = getattr(instance, nested_name, None)
            if resource is not None:
                current[f"{name}.{nested_name.lstrip('_')}"] = id(resource)
    chat_openai = getattr(sys.modules.get("langchain_openai"), "ChatOpenAI", None)
    if chat_openai is not None:
        structured_radio = _cached_field("src.agents.radio_agent", "_structured_llm")
        rag_agent = _cached_field("src.agents.rag_agent", "_rag_agent")
        radio_client = getattr(getattr(structured_radio, "first", None), "bound", None)
        for name, client in (
            ("N29.chat_openai", radio_client),
            ("N30.chat_openai", _rag_chat_model(rag_agent)),
        ):
            if isinstance(client, chat_openai):
                current[name] = id(client)
    return current


def _new_resource_instances(previous: dict[str, int], current: dict[str, int]) -> dict[str, int]:
    return {name: int(previous.get(name) != resource_id) for name, resource_id in current.items()}


def _close_cached_rag_retriever() -> bool:
    """Release an already-loaded local Qdrant client without importing RAG on cold runs."""
    retriever_module = sys.modules.get("src.rag.retriever")
    if retriever_module is None:
        return True
    close_cached_retriever = getattr(retriever_module, "close_cached_retriever", None)
    if close_cached_retriever is None:
        return False
    try:
        return bool(close_cached_retriever())
    except Exception:
        return False


def run_simulation_result(
    args: Namespace,
    *,
    request_id: str,
    t0_ns: int,
    on_progress: Callable[[str], None] | None = None,
    console: Console | None = None,
) -> RunResult:
    """Run one validated simulation and return its lap and timing diagnostics."""
    console = console or Console()
    t1_ns: int | None = None
    t2_ns: int | None = None
    prewarm_succeeded = False
    process_status = 1
    lap_counts: Counter[str] = Counter()
    lap_trace: list[dict[str, object]] = []
    corpus_counts: tuple[int, int] | None = None
    worker_healthy = True
    error_type: str | None = None
    resource_ids_before_t1: dict[str, int] | None = None
    constructions_before_t1: dict[str, int] = {}
    constructions_after_t1: dict[str, int] = {}
    previous_resource_ids = dict(_previous_resource_ids)

    def report_progress(stage: str) -> None:
        if on_progress is not None:
            on_progress(stage)

    try:
        try:
            with setup_run(
                no_llm=args.no_llm,
                provider=args.provider,
                profile=getattr(args, "profile", None),
                plan_selection=getattr(args, "plan_selection", None),
            ) as mode:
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
                report_progress("race_data_loaded")

                radio = RadioSession(args, race.laps_df, console)
                report_progress("radio_ready")
                with console.status("[dim]Loading agents…[/dim]", spinner="dots"):
                    prewarm_succeeded = prewarm_agents(mode)
                report_progress("prewarm_complete")
                if not prewarm_succeeded:
                    console.print(
                        "Warmup incomplete. Inference will retry on the first lap.", style="yellow"
                    )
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

                def start_lap(lap_num: int) -> None:
                    report_progress(f"lap_started:{lap_num}")
                    renderer.start_lap(lap_num)

                def start_inference(_lap_num: int) -> None:
                    nonlocal t1_ns, resource_ids_before_t1, constructions_before_t1
                    if t1_ns is None:
                        t1_ns = time.perf_counter_ns()
                        resource_ids_before_t1 = _resource_instance_ids()
                        constructions_before_t1 = _new_resource_instances(
                            previous_resource_ids, resource_ids_before_t1
                        )

                with renderer:
                    outcomes = iter_lap_outcomes(
                        race,
                        radio,
                        driver=args.driver,
                        profile=mode.profile,
                        rival=args.rival,
                        on_start=start_lap,
                        on_inference_start=start_inference,
                    )
                    for outcome in outcomes:
                        if mode.provider == "chatgpt" and outcome.error is not None:
                            lap_counts[outcome.status] += 1
                            raise outcome.error
                        rendered = renderer.render(outcome)
                        lap_counts[rendered.status] += 1
                        recommendation = rendered.recommendation
                        action = (
                            getattr(recommendation.action, "value", recommendation.action)
                            if rendered.status == "OK" and recommendation is not None
                            else None
                        )
                        telemetry = rendered.telemetry
                        lap_trace.append(
                            {
                                "lap": rendered.lap_num,
                                "status": rendered.status,
                                "input_fingerprint": rendered.input_fingerprint,
                                "history_fingerprint": (
                                    hashlib.sha256(
                                        rendered.prior_history.encode("utf-8")
                                    ).hexdigest()
                                    if rendered.prior_history is not None
                                    else None
                                ),
                                "call_changed": rendered.call_changed,
                                "action": action,
                                "recommendation": (
                                    {
                                        "action": action,
                                        "pit_lap_target": recommendation.pit_lap_target,
                                        "compound_next": recommendation.compound_next,
                                        "undercut_target": recommendation.undercut_target,
                                        "confidence": recommendation.confidence,
                                        "reasoning": recommendation.reasoning,
                                        "scenario_scores": recommendation.scenario_scores,
                                    }
                                    if rendered.status == "OK" and recommendation is not None
                                    else None
                                ),
                                "row": (
                                    {
                                        "compound": telemetry.compound,
                                        "tyre_life": telemetry.tyre_life,
                                        "position": telemetry.position,
                                        "lap_time_s": telemetry.lap_time_s,
                                        "gap_ahead_s": telemetry.gap_ahead_s,
                                        "rival": (
                                            {
                                                key: telemetry.rival.get(key)
                                                for key in (
                                                    "driver",
                                                    "position",
                                                    "interval_to_driver_s",
                                                )
                                            }
                                            if telemetry.rival is not None
                                            else None
                                        ),
                                    }
                                    if telemetry is not None
                                    else None
                                ),
                            }
                        )
                        if rendered.status == "OK" and action is not None and t2_ns is None:
                            t2_ns = time.perf_counter_ns()
                        summary.record(rendered)
                        report_progress(f"lap_rendered:{rendered.lap_num}:{rendered.status}")

                process_status = summary.print(
                    console,
                    elapsed_s=time.monotonic() - started_at,
                    corpus_counts=corpus_counts,
                    verbose=args.verbose,
                )
        except Exception as error:
            error_type = type(error).__name__
            process_status = 1
            worker_healthy = False
            console.print(
                f"  [red]Simulation stopped with {error_type}; lap results may be partial.[/red]"
            )
    finally:
        worker_healthy = _close_cached_rag_retriever() and worker_healthy

    current_resource_ids = _resource_instance_ids()
    if resource_ids_before_t1 is None:
        constructions_before_t1 = _new_resource_instances(
            previous_resource_ids, current_resource_ids
        )
    else:
        constructions_after_t1 = _new_resource_instances(
            resource_ids_before_t1, current_resource_ids
        )
    resource_construction_counts = dict(constructions_before_t1)
    for name, count in constructions_after_t1.items():
        resource_construction_counts[name] = resource_construction_counts.get(name, 0) + count
    _previous_resource_ids.clear()
    _previous_resource_ids.update(current_resource_ids)

    lap_status_counts = {
        status: lap_counts[status] for status in ("OK", "ERROR", "DNF", "INCOMPLETE")
    }
    return RunResult(
        request_id=request_id,
        process_status=process_status,
        provider=None if args.no_llm else args.provider,
        lap_status_counts=lap_status_counts,
        prewarm_succeeded=prewarm_succeeded,
        worker_healthy=worker_healthy,
        t0_ns=t0_ns,
        t1_ns=t1_ns,
        t2_ns=t2_ns,
        worker_pid=os.getpid(),
        used_fallback=False,
        radio_corpus_counts=corpus_counts,
        error_type=error_type,
        resource_construction_counts=resource_construction_counts,
        resource_construction_after_t1=constructions_after_t1,
        lap_trace=tuple(lap_trace),
    )


def run_simulation(args: Namespace, console: Console | None = None) -> int:
    """Run with an inclusive args.lap_range tuple or None for the full race."""
    result = run_simulation_result(
        args,
        request_id="standalone",
        t0_ns=time.perf_counter_ns(),
        console=console,
    )
    return result.process_status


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

    args = parse_and_validate(prog="python -m scripts.cli.simulate", interactive=True)
    status = run_cli(args)
    if status:
        raise SystemExit(status)


if __name__ == "__main__":
    main()
