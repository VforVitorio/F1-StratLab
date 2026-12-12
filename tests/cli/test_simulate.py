"""Verify composition of one validated CLI run without model or network calls."""

from __future__ import annotations

import os
import sys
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


@pytest.fixture(autouse=True)
def manual_refresh(monkeypatch):
    monkeypatch.setattr(render, "Live", partial(Live, auto_refresh=False))
    monkeypatch.setattr(simulate, "prewarm_agents", lambda _mode: None)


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
    for _ in range(2):
        assert simulate.run_simulation(_args(), console) == 0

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
