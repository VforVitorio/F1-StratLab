"""Compare persistent menu runs with fresh executions of the protected PMV."""

from __future__ import annotations

import hashlib
import multiprocessing
import pickle
import sys
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest
from pmv_baseline import (
    PMV_SCRIPT,
    PMV_SHA256,
    BaselineConsole,
    file_hash,
    install_network_guard,
    require_offline,
)
from rich.console import Console

from scripts.cli import runner
from scripts.cli import worker as worker_module
from scripts.cli.laps import _lap_input_fingerprint
from scripts.cli.worker import PersistentSimulationWorker

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT.parents[1] / "data" if ROOT.parent.name == ".worktrees" else ROOT / "data"
_REAL_WORKER_MAIN = worker_module._worker_main


@contextmanager
def _observe_inference():
    import pandas as pd

    from src.strategy.inference import engine

    run_lap = engine.run_lap
    calls = []

    def observe(state, frame, lap_state, *, profile, memory):
        history = memory.block()
        frame_bytes = pd.util.hash_pandas_object(frame).to_numpy().tobytes()
        call = {
            "lap": state.lap,
            "profile": profile,
            "input": _lap_input_fingerprint(state, lap_state, history),
            "featured": (tuple(frame.columns), hashlib.sha256(frame_bytes).hexdigest()),
            "history": history,
            "track_status": lap_state["weather"]["track_status"],
            "radio_count": len(state.radio_msgs),
            "rcm_messages": [event["message"] for event in state.rcm_events],
        }
        calls.append(call)
        recommendation, outputs, timings = run_lap(
            state, frame, lap_state, profile=profile, memory=memory
        )
        call["decision"] = recommendation.model_dump(mode="json")
        call["safety_car"] = outputs["situation_out"].sc_active
        return recommendation, outputs, timings

    with patch.object(engine, "run_lap", observe):
        yield calls


def _capture_worker(connection, provider, plan_selection, capture_dir):
    attempts = install_network_guard()
    from scripts.cli import simulate

    run_simulation = simulate.run_simulation_result

    def capture(args, *, request_id, **kwargs):
        terminal = BaselineConsole()
        with _observe_inference() as calls:
            result = run_simulation(args, request_id=request_id, console=terminal, **kwargs)
        require_offline(attempts, [])
        capture = {
            "calls": calls,
            "terminal": terminal.normalized(),
            "status": result.process_status,
        }
        (capture_dir / request_id).write_bytes(pickle.dumps(capture))
        return result

    with patch.object(simulate, "run_simulation_result", capture):
        _REAL_WORKER_MAIN(connection, provider, plan_selection)


def _capture_legacy(cli_args, destination):
    attempts = install_network_guard()
    terminal = BaselineConsole()
    status = 0
    with _observe_inference() as calls:
        # The PMV imports run_lap into its own namespace.
        from scripts import run_simulation_cli as pmv

        with (
            patch.object(sys, "argv", [str(ROOT / PMV_SCRIPT), *cli_args, "--no-first-run"]),
            patch.object(pmv, "console", terminal),
        ):
            try:
                pmv.main()
            except SystemExit as error:
                status = error.code
    require_offline(attempts, [])
    capture = {"calls": calls, "terminal": terminal.normalized(), "status": status}
    destination.write_bytes(pickle.dumps(capture))


def _run_legacy(cli_args, destination):
    context = multiprocessing.get_context("spawn")
    process = context.Process(target=_capture_legacy, args=(cli_args, destination))
    process.start()
    try:
        process.join(timeout=180)
        assert process.exitcode == 0, "One-shot PMV failed or exceeded three minutes"
    finally:
        if process.is_alive():
            process.kill()
            process.join()
        process.close()
    return pickle.loads(destination.read_bytes())


@pytest.mark.data
def test_single_and_h2h_runs_keep_fresh_state_in_one_worker(monkeypatch, tmp_path) -> None:
    required = [
        DATA_ROOT / "processed/laps_featured_2025.parquet",
        DATA_ROOT / "models/tire_degradation/routing_config.json",
        DATA_ROOT / "models/overtake_probability/lgbm_overtake_v1.pkl",
    ]
    for race in ("Melbourne", "Shanghai"):
        required.append(DATA_ROOT / "raw/2025" / race / "laps.parquet")
    for slug in ("australia", "china"):
        base = DATA_ROOT / "processed"
        required.extend(
            [
                base / "race_radios/2025" / slug / "radios.parquet",
                base / "race_radios/2025" / slug / "rcm.parquet",
                base / "radio_nlp/2025" / slug / "transcripts.json",
            ]
        )
    missing = next((path for path in required if not path.is_file()), None)
    if missing is not None:
        pytest.skip(f"Local 2025 simulation asset missing: {missing.relative_to(DATA_ROOT)}")
    assert file_hash(ROOT / PMV_SCRIPT) == PMV_SHA256

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(DATA_ROOT))
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "-1")
    monkeypatch.setattr(runner, "console", Console(quiet=True))
    monkeypatch.setattr(
        worker_module, "_worker_main", partial(_capture_worker, capture_dir=tmp_path)
    )
    selection = ("Melbourne", "NOR", None, "5-7")
    monkeypatch.setattr(runner, "pick_race", lambda _races: selection[0])
    monkeypatch.setattr(runner, "pick_driver", lambda *_args, raw_dir: (selection[1], "McLaren"))
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_args, raw_dir: selection[2])
    monkeypatch.setattr(runner, "pick_laps", lambda *_args: selection[3])
    monkeypatch.setattr(runner, "pick_provider", lambda _dotenv_path: "no-llm")

    baseline = {}
    captures = []
    results = []
    with PersistentSimulationWorker() as worker:
        original_run = worker.run

        def capture_run(args, fallback_cmd, *, request_id, t0_ns):
            assert (args.gp_name, args.driver, args.rival, args.laps) == selection
            assert Path(args.raw_dir) == DATA_ROOT / "raw/2025"
            assert args.team == "McLaren" and args.no_llm and args.provider is None
            if selection not in baseline:
                baseline[selection] = _run_legacy(fallback_cmd[2:], tmp_path / "pmv-capture")
            expected = baseline[selection]
            result = original_run(args, fallback_cmd, request_id=request_id, t0_ns=t0_ns)
            assert result.worker_pid is not None
            assert result.process_status == expected["status"] == 0
            assert result.lap_status_counts == {"OK": 3, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0}
            assert result.prewarm_succeeded is True and result.worker_healthy is True
            assert result.provider is None and not result.used_fallback
            assert result.radio_corpus_counts == (
                (14, 90) if args.gp_name == "Melbourne" else (40, 21)
            )
            actual = pickle.loads((tmp_path / request_id).read_bytes())
            assert actual == expected
            assert [lap["input_fingerprint"] for lap in result.lap_trace] == [
                call["input"] for call in actual["calls"]
            ]
            assert len(actual["terminal"]["rendered_rows"]) == 3
            results.append(result)
            captures.append(actual["calls"])
            return result

        worker.run = capture_run
        races = ["Melbourne", "Shanghai"]
        for selection in (
            ("Melbourne", "NOR", None, "5-7"),
            ("Melbourne", "NOR", "VER", "33-35"),
            ("Shanghai", "PIA", None, "33-35"),
            ("Melbourne", "NOR", None, "5-7"),
        ):
            handler = runner.run_h2h if selection[2] else runner.run_single
            handler(races, ROOT, ROOT / "scripts", worker)

    first, safety_car, next_race, returned = captures
    assert len({result.worker_pid for result in results}) == 1
    assert all(not any(result.resource_construction_counts.values()) for result in results[1:])
    assert any(call["radio_count"] for call in first)
    assert [call["safety_car"] for call in safety_car] == [False, True, True]
    assert "SAFETY CAR DEPLOYED" in safety_car[1]["rcm_messages"]
    assert "SAFETY CAR DEPLOYED" in safety_car[2]["rcm_messages"]
    assert [call["safety_car"] for call in next_race] == [False, False, False]
    assert all(calls[0]["history"] is None and calls[1]["history"] for calls in captures)
    assert first == returned
