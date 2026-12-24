"""Verify composition of one validated CLI run without model or network calls."""

from __future__ import annotations

import os
import sys
import time
from argparse import Namespace
from functools import partial
from io import StringIO
from types import SimpleNamespace

import pandas as pd
import pytest
from rich.console import Console
from rich.live import Live

from scripts.cli import laps, race_data, radio, render, simulate
from scripts.cli.race_data import RaceData
from src.f1_strat_manager.plan_selection import PlanSelection, require_plan_selection


@pytest.fixture(autouse=True)
def manual_refresh(monkeypatch):
    monkeypatch.setattr(render, "Live", partial(Live, auto_refresh=False))
    monkeypatch.setattr(simulate, "prewarm_agents", lambda _mode: True)


def _args() -> Namespace:
    return Namespace(
        no_llm=True,
        provider="openai",
        raw_dir="data/raw/2025",
        gp_name="Melbourne",
        featured="data/processed/laps_featured_2025.parquet",
        year=2025,
        driver="NOR",
        team="McLaren",
        interval=0.0,
        lap_range=(5, 6),
        no_real_radios=False,
        radio_every=0,
        whisper_model="base",
        rival=None,
        verbose=False,
    )


def _race(run_number: int) -> RaceData:
    states = [
        {
            "run_number": run_number,
            "lap_number": lap,
            "driver": {
                "position": 1,
                "tyre_life": lap,
                "lap_time_s": 90.0 + lap,
                "compound": "MEDIUM",
            },
            "rivals": [],
        }
        for lap in (5, 6)
    ]
    replay = SimpleNamespace(total_laps=6, replay=lambda: iter(states))
    return RaceData(pd.DataFrame(), replay, 5, 6, {"MEDIUM": "C4"})


def _recommendation(action: str) -> SimpleNamespace:
    return SimpleNamespace(
        action=action,
        confidence=0.75,
        scenario_scores={
            "STAY_OUT": 0.6,
            "PIT_NOW": 0.4,
            "UNDERCUT": 0.0,
            "OVERCUT": 0.0,
        },
        reasoning="Maintain track position.",
        pace_mode="NEUTRAL",
        risk_posture="BALANCED",
        pit_lap_target=None,
        compound_next=None,
        undercut_target=None,
        regulation_context="",
    )


def _install_fake_inference(monkeypatch, calls, renderable, *, tire_outputs=None):
    tire_outputs = tire_outputs or {}

    def build_state(lap_state, *, driver):
        assert driver == "NOR"
        return SimpleNamespace(
            lap=lap_state["lap_number"],
            radio_msgs=[],
            rcm_events=[],
        )

    def run_lap(state, _laps_df, lap_state, *, profile, memory):
        calls.append(
            {
                "run": lap_state["run_number"],
                "lap": lap_state["lap_number"],
                "radio_control": list(state.rcm_events),
                "history": memory.block(),
                "profile": profile,
                "frame": renderable(),
            }
        )
        action = "STAY_OUT" if lap_state["lap_number"] == 5 else "PIT_NOW"
        outputs = {
            "pace_out": None,
            "tire_out": tire_outputs.get(lap_state["lap_number"]),
            "situation_out": None,
            "pit_out": None,
            "radio_out": None,
            "regulation_context": "",
        }
        return _recommendation(action), outputs, {}

    monkeypatch.setattr(laps, "build_race_state", build_state)
    monkeypatch.setitem(
        sys.modules,
        "src.strategy.inference.engine",
        SimpleNamespace(run_lap=run_lap),
    )


@pytest.mark.parametrize("fail", [False, True])
def test_chatgpt_simulation_scopes_selection_and_stops_on_inference_error(monkeypatch, fail):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "b" * 64)
    monkeypatch.setenv("F1_CHATGPT_MODEL", "ambient-model")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))

    selected = PlanSelection("a" * 64, "synthetic-model")
    observed = []

    def inspect_inference():
        observed.append((os.environ["F1_LLM_PROVIDER"], require_plan_selection()))
        assert "OPENAI_API_KEY" not in os.environ
        if fail:
            raise RuntimeError("synthetic transport detail")

    _install_fake_inference(monkeypatch, [], inspect_inference)
    args = _args()
    args.provider = "chatgpt"
    args.no_llm = False
    args.no_real_radios = True
    args.profile = "fast"
    args.plan_selection = selected
    stream = StringIO()
    console = Console(file=stream, width=160, force_terminal=False)

    result = simulate.run_simulation_result(args, request_id="plan", t0_ns=1, console=console)

    assert observed == [("chatgpt", selected)] * (1 if fail else 2)
    assert result.process_status == int(fail)
    assert result.worker_healthy is not fail
    assert result.lap_status_counts["ERROR" if fail else "OK"] == (1 if fail else 2)
    assert "chatgpt" in stream.getvalue()
    assert "synthetic transport detail" not in stream.getvalue()
    assert os.environ["F1_LLM_PROVIDER"] == "lmstudio"
    assert require_plan_selection() == PlanSelection("b" * 64, "ambient-model")


def test_two_runs_get_fresh_replay_memory_tracker_and_summary(monkeypatch):
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    data_runs = []

    def load_data(**kwargs):
        data_runs.append(kwargs)
        return _race(len(data_runs))

    monkeypatch.setattr(race_data, "load_race_data", load_data)
    corpus_sessions = []

    class Corpus:
        def __init__(self, run_number):
            self.run_number = run_number

        def total_radios(self):
            return self.run_number

        def total_rcms(self):
            return self.run_number

        def radios_for_lap(self, lap):
            if self.run_number == 1 and lap == 5:
                return [], [{"event_type": "SAFETY_CAR_DEPLOYED"}]
            return [], []

    def load_corpus(_args, _laps_df, _console):
        corpus = Corpus(len(corpus_sessions) + 1)
        corpus_sessions.append(corpus)
        return corpus

    monkeypatch.setattr(radio, "_load_corpus", load_corpus)
    calls = []
    stream = StringIO()
    console = Console(file=stream, width=160, height=28, force_terminal=False)
    frames = []
    real_live = render.Live

    def track_live(*args, **kwargs):
        live = real_live(*args, **kwargs)
        frames.append(live)
        return live

    def renderable():
        assert frames[-1].is_started
        frame_text = StringIO()
        Console(file=frame_text, width=160).print(frames[-1].get_renderable())
        return frame_text.getvalue()

    monkeypatch.setattr(render, "Live", track_live)
    _install_fake_inference(monkeypatch, calls, renderable)
    results = [
        simulate.run_simulation_result(
            _args(),
            request_id=f"run-{index}",
            t0_ns=time.perf_counter_ns(),
            console=console,
        )
        for index in range(2)
    ]

    assert all(result.process_status == 0 for result in results)
    assert [row["action"] for row in results[0].lap_trace] == ["STAY_OUT", "PIT_NOW"]
    assert all(
        len(row["input_fingerprint"]) == 64 for result in results for row in result.lap_trace
    )
    assert (
        results[0].lap_trace[0]["input_fingerprint"] != results[1].lap_trace[0]["input_fingerprint"]
    )
    assert results[0].lap_trace[1]["history_fingerprint"] is not None
    assert results[0].lap_trace[1]["call_changed"] is True

    assert len(data_runs) == len(corpus_sessions) == 2
    assert data_runs[0]["lap_range"] == data_runs[1]["lap_range"] == (5, 6)
    assert os.environ["F1_LLM_PROVIDER"] == "lmstudio"
    assert [(call["run"], call["lap"]) for call in calls] == [
        (1, 5),
        (1, 6),
        (2, 5),
        (2, 6),
    ]
    assert calls[0]["radio_control"] == [{"event_type": "SAFETY_CAR_DEPLOYED"}]
    assert calls[1]["radio_control"][0]["message"] == "SAFETY CAR DEPLOYED"
    assert calls[2]["radio_control"] == calls[3]["radio_control"] == []
    assert calls[0]["history"] is None and calls[2]["history"] is None
    assert "STAY_OUT" in calls[1]["history"]
    assert calls[0]["profile"] == calls[1]["profile"] == "no-llm"
    assert len(frames) == 2 and frames[0] is not frames[1]
    assert "Lap 5" in calls[1]["frame"]
    assert "lap 5 / 6" in calls[2]["frame"]
    assert "Lap 6" not in calls[2]["frame"]

    output = stream.getvalue()
    assert output.count("Run complete") == 2
    assert output.count("why this call changed") == 2
    assert output.count("STAY_OUT·1  PIT_NOW·1") == 2
    assert "STAY_OUT·2" not in output


def test_resource_snapshot_distinguishes_whisper_transcriber_from_loaded_weights(monkeypatch):
    from src.nlp import radio_runner

    monkeypatch.setattr(radio_runner, "_WHISPER_SINGLETON", None)
    weights = object()
    monkeypatch.setitem(sys.modules, "whisper", SimpleNamespace(load_model=lambda _: weights))
    transcriber = radio_runner._get_whisper("turbo")

    unloaded = simulate._resource_instance_ids()
    assert unloaded["N30.whisper.agent"] == id(transcriber)
    assert "N30.whisper.model" not in unloaded
    transcriber.ensure_loaded()
    loaded = simulate._resource_instance_ids()
    assert loaded["N30.whisper.model"] == id(weights)
    assert simulate._new_resource_instances(unloaded, loaded)["N30.whisper.model"] == 1
    transcriber.ensure_loaded()
    assert (
        simulate._new_resource_instances(loaded, simulate._resource_instance_ids())[
            "N30.whisper.model"
        ]
        == 0
    )


def test_resource_snapshot_reads_clients_from_real_radio_and_rag_factories(monkeypatch):
    from langchain_openai import ChatOpenAI

    from src.agents import radio_agent, rag_agent

    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(radio_agent, "_structured_llm", None)
    monkeypatch.setattr(rag_agent, "_rag_agent", None)
    constructors = []
    original_init = ChatOpenAI.__init__

    def observe_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        constructors.append(self)

    monkeypatch.setattr(ChatOpenAI, "__init__", observe_init)

    empty = simulate._resource_instance_ids()
    assert "N29.chat_openai" not in empty
    assert "N30.chat_openai" not in empty
    radio_agent._get_radio_llm()
    rag_agent.get_rag_react_agent()
    loaded = simulate._resource_instance_ids()
    assert (loaded["N29.chat_openai"], loaded["N30.chat_openai"]) == tuple(map(id, constructors))
    radio_agent._get_radio_llm()
    rag_agent.get_rag_react_agent()
    assert simulate._resource_instance_ids() == loaded
    assert len(constructors) == 2


def test_invalid_tire_panel_reports_error_and_finishes_next_lap(monkeypatch):
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))
    args = _args()
    args.no_real_radios = True
    calls = []
    _install_fake_inference(
        monkeypatch,
        calls,
        lambda: None,
        tire_outputs={5: SimpleNamespace(laps_to_cliff_p50=float("nan"))},
    )
    stream = StringIO()
    console = Console(file=stream, width=200, force_terminal=False)

    assert simulate.run_cli(args, console) == 0

    assert [call["lap"] for call in calls] == [5, 6]
    output = stream.getvalue()
    lines = [" ".join(line.split()) for line in output.splitlines()]
    history = [line for line in lines if line.startswith(("5 MED/C4 ", "6 MED/C4 "))]
    assert len(history) == 2
    assert history[0].startswith("5 MED/C4 5 1 — — [ERROR] cannot convert float NaN")
    assert history[1].startswith("6 MED/C4 6 1 96.000 — PIT_NOW")
    assert "Lap 6" in output
    assert "Lap 5" not in output
    assert "Run complete" in output
    assert "2 lap(s) · 1 error(s)" in output
    assert "PIT_NOW·1  ERROR·1" in output
    assert "STAY_OUT·1" not in output
    assert "LAP 5: ValueError: cannot convert float NaN to integer" in output


def test_interrupt_closes_live_prints_once_and_returns_130(monkeypatch):
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))
    args = _args()
    args.no_real_radios = True
    args.rival = None
    exited = []
    real_exit = render.LapRenderer.__exit__

    def record_exit(self, *values):
        real_exit(self, *values)
        assert not self._live.is_started
        exited.append(True)

    def interrupt(_race, _radio, *, on_start, **_kwargs):
        on_start(5)
        raise KeyboardInterrupt

    monkeypatch.setattr(render.LapRenderer, "__exit__", record_exit)
    monkeypatch.setattr(laps, "iter_lap_outcomes", interrupt)
    stream = StringIO()
    console = Console(file=stream, width=160, height=28, force_terminal=False)

    original_print = console.print

    def print_after_cleanup(*args, **kwargs):
        if args and isinstance(args[0], str) and "Interrupted." in args[0]:
            assert exited == [True]
        original_print(*args, **kwargs)

    monkeypatch.setattr(console, "print", print_after_cleanup)
    assert simulate.run_cli(args, console) == 130
    output = stream.getvalue()
    assert exited == [True]
    assert output.count("Interrupted.") == 1
    assert "Traceback" not in output


def test_run_result_counts_rendered_status_and_records_timing(monkeypatch):
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))

    class QuietRadio:
        corpus_counts = (0, 0)

        def apply_to_lap(self, *args, **kwargs):
            return None

    monkeypatch.setattr(radio, "RadioSession", lambda *_args: QuietRadio())
    calls = []
    _install_fake_inference(monkeypatch, calls, lambda: None)
    real_detail = render._detail_panel
    rendered_ns = []

    def fail_second_render(outcome, telemetry, **kwargs):
        if outcome.lap_num == 6:
            raise ValueError("render conversion failed")
        return real_detail(outcome, telemetry, **kwargs)

    monkeypatch.setattr(render, "_detail_panel", fail_second_render)
    real_render = render.LapRenderer.render

    def record_render(self, outcome):
        result = real_render(self, outcome)
        rendered_ns.append(time.perf_counter_ns())
        return result

    monkeypatch.setattr(render.LapRenderer, "render", record_render)
    monkeypatch.setattr(simulate, "_close_cached_rag_retriever", lambda: True, raising=False)
    resource_snapshots = iter(
        (
            {"N25.agent": 1, "N26.no-llm.agent": 2},
            {"N25.agent": 1, "N26.no-llm.agent": 2, "late-model": 3},
        )
    )
    monkeypatch.setattr(simulate, "_previous_resource_ids", {"N25.agent": 1})
    monkeypatch.setattr(simulate, "_resource_instance_ids", lambda: next(resource_snapshots))
    progress = []
    stream = StringIO()
    console = Console(file=stream, width=160, force_terminal=False)

    result = simulate.run_simulation_result(
        _args(),
        request_id="result-test",
        t0_ns=1,
        on_progress=progress.append,
        console=console,
    )

    assert result.request_id == "result-test"
    assert result.process_status == 0
    assert result.lap_status_counts == {"OK": 1, "ERROR": 1, "DNF": 0, "INCOMPLETE": 0}, (
        stream.getvalue()
    )
    assert result.prewarm_succeeded is True
    assert result.worker_healthy is True
    assert result.radio_corpus_counts == (0, 0)
    assert result.worker_pid == os.getpid()
    assert result.used_fallback is False
    assert result.t0_ns == 1
    assert result.t1_ns is not None and result.t1_ns >= result.t0_ns
    assert result.t2_ns is not None and result.t2_ns >= result.t1_ns
    assert result.t2_ns >= rendered_ns[0]
    assert result.resource_construction_counts == {
        "N25.agent": 0,
        "N26.no-llm.agent": 1,
        "late-model": 1,
    }
    assert result.resource_construction_after_t1 == {
        "N25.agent": 0,
        "N26.no-llm.agent": 0,
        "late-model": 1,
    }
    assert result.resource_construction_before_t1 == {
        "N25.agent": 0,
        "N26.no-llm.agent": 1,
        "late-model": 0,
    }
    assert "race_data_loaded" in progress
    assert "radio_ready" in progress
    assert "prewarm_complete" in progress
    assert any(item.startswith("lap_started:") for item in progress)


def test_fatal_rag_state_survives_lap_error_conversion(monkeypatch):
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))

    class QuietRadio:
        corpus_counts = (0, 0)

        def apply_to_lap(self, *args, **kwargs):
            return None

    def fail_retrieval(*_args, **_kwargs):
        raise RuntimeError("corrupt RAG store")

    monkeypatch.setattr(radio, "RadioSession", lambda *_args: QuietRadio())
    monkeypatch.setitem(
        sys.modules,
        "src.strategy.inference.engine",
        SimpleNamespace(run_lap=fail_retrieval),
    )
    retriever = SimpleNamespace(close_cached_retriever=lambda: False)
    monkeypatch.setitem(sys.modules, "src.rag.retriever", retriever)
    console = Console(file=StringIO(), width=160, force_terminal=False)

    result = simulate.run_simulation_result(
        _args(), request_id="fatal-rag", t0_ns=1, console=console
    )

    assert result.process_status == 0
    assert result.lap_status_counts == {"OK": 0, "ERROR": 2, "DNF": 0, "INCOMPLETE": 0}
    assert result.worker_healthy is False


def test_run_result_preserves_partial_laps_and_timing_after_fatal_exception(monkeypatch):
    monkeypatch.setattr(race_data, "load_race_data", lambda **_: _race(1))
    _install_fake_inference(monkeypatch, [], lambda: None)
    monkeypatch.setattr(simulate, "_close_cached_rag_retriever", lambda: True)

    class QuietRadio:
        corpus_counts = (0, 0)

        def apply_to_lap(self, *args, **kwargs):
            return None

    monkeypatch.setattr(radio, "RadioSession", lambda *_args: QuietRadio())

    def fail_summary(*_args, **_kwargs):
        raise RuntimeError("summary failed")

    monkeypatch.setattr("scripts.cli.summary.RunSummary.print", fail_summary)
    console = Console(file=StringIO(), width=160, force_terminal=False)

    result = simulate.run_simulation_result(
        _args(), request_id="partial-run", t0_ns=1, console=console
    )

    assert result.process_status == 1
    assert result.error_type == "RuntimeError"
    assert result.lap_status_counts == {"OK": 2, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0}
    assert result.t1_ns is not None and result.t1_ns >= result.t0_ns
    assert result.t2_ns is not None and result.t2_ns >= result.t1_ns
    assert result.worker_healthy is False
