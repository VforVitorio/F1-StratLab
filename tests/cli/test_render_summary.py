"""Exercise Rich rendering and summary with local deterministic lap outcomes."""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from functools import partial
from io import StringIO
from types import SimpleNamespace

import pandas as pd
import pytest
from rich.console import Console
from rich.live import Live

from scripts.cli import laps, render
from scripts.cli.race_data import RaceData
from scripts.cli.render import LapRenderer
from scripts.cli.summary import RunSummary


@pytest.fixture(autouse=True)
def manual_refresh(monkeypatch):
    # Keep real terminal rendering but let each outcome drive refresh synchronously.
    monkeypatch.setattr(render, "Live", partial(Live, auto_refresh=False))


def _plain(text):
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).replace("\r", "\n")


def _recommendation(action):
    return SimpleNamespace(
        action=action,
        reasoning="Protect track position.",
        confidence=0.85,
        scenario_scores={"STAY_OUT": 0.62, "PIT_NOW": {"score": 0.7}, "UNDERCUT": None},
        pace_mode="PUSH",
        risk_posture="AGGRESSIVE",
        target_lap_time_s=88.3,
        pit_lap_target=7,
        compound_next="HARD",
        undercut_target="VER",
        expected_stint_end=22,
        contingencies=[SimpleNamespace(trigger="Safety car", switch_to="PIT_NOW", priority="HIGH")],
        key_risks=["Traffic"],
        regulation_context="Article 30.5",
    )


def test_error_scrollback_recovery_and_digest(monkeypatch):
    stream = StringIO()
    console = Console(
        file=stream,
        width=200,
        height=28,
        color_system=None,
        force_terminal=True,
        force_interactive=True,
        legacy_windows=False,
        _environ={"TERM": "xterm-256color"},
    )
    summary = RunSummary()
    calls = []
    elapsed_by_lap = {5: 0.6, 6: 1.2, 7: 1.8}
    rival = {
        "driver": "VER",
        "position": 2,
        "compound": "MEDIUM",
        "tyre_life": 6,
        "interval_to_driver_s": -1.25,
    }
    states = [
        {
            "lap_number": lap,
            "rivals": [rival],
            "driver": {
                "position": position,
                "tyre_life": age,
                "lap_time_s": lap_time,
                "compound": compound,
            },
        }
        for lap, position, age, lap_time, compound in [
            (5, 3, 5, 88.125, "MEDIUM"),
            (6, 3, 6, 88.250, "MEDIUM"),
            (7, 2, 1, 89.375, "HARD"),
            (8, None, 2, 87.5, "HARD"),
        ]
    ]
    states.append({"lap_number": 9})

    def infer(state, frame, lap_state, **kwargs):
        lap = lap_state["lap_number"]
        calls.append(lap)
        if lap == 6:
            raise RuntimeError("local inference failed")
        rec = _recommendation("STAY_OUT" if lap == 5 else "PIT_NOW")
        outputs = {
            "pace_out": None,
            "tire_out": None,
            "situation_out": None,
            "pit_out": None if lap == 5 else SimpleNamespace(stop_duration_p50=2.8),
            "regulation_context": "" if lap == 5 else "Article 30.5",
            "radio_out": SimpleNamespace(alerts=[{"intent": "PROBLEM"}]),
        }
        return rec, outputs, {}

    monkeypatch.setattr(laps, "build_race_state", lambda state, *, driver: object())
    monkeypatch.setitem(
        sys.modules, "src.strategy.inference.engine", SimpleNamespace(run_lap=infer)
    )
    race = RaceData(pd.DataFrame(), SimpleNamespace(replay=lambda: iter(states)), 5, 9, {})
    radio = SimpleNamespace(apply_to_lap=lambda *args, **kwargs: None)

    renderer = LapRenderer(
        console, lap_end=9, has_rival=True, tyre_allocation={"MEDIUM": "C4", "HARD": "C3"}
    )
    with renderer:
        outcomes = laps.iter_lap_outcomes(
            race, radio, driver="NOR", profile="rich", rival="VER", on_start=renderer.start_lap
        )
        for outcome in outcomes:
            rendered = renderer.render(outcome)
            summary.record(replace(rendered, elapsed_s=elapsed_by_lap.get(outcome.lap_num)))
            if outcome.lap_num == 6:
                assert "Lap 5" in stream.getvalue().split("[ERROR]", 1)[1]
                assert "Traceback" not in stream.getvalue()
        assert "Run complete" not in stream.getvalue()
    closed_at = stream.tell()
    status = summary.print(console, elapsed_s=6.0, corpus_counts=(4, 2), verbose=True)
    assert status == 0
    assert calls == [5, 6, 7]

    scrollback = _plain(stream.getvalue()[:closed_at])
    history = [
        " ".join(line.split())
        for line in scrollback.splitlines()
        if re.search(r"^\s*[5-9]\s+(?:MED|HAR|—)", line)
    ]
    assert history == [
        "5 MED/C4 5 3 88.125 1.25 P2 MED/6 -1.2s STAY_OUT·PUSH·AGG → L7 HARD vs VER "
        "0.85 0.620 0.700 -- 0.000 Protect track position.",
        "6 MED/C4 6 3 — 1.25 — [ERROR] local inference failed",
        "7 HAR/C3 1 2 89.375 — P2 MED/6 -1.2s PIT_NOW·PUSH·AGG → L7 HARD vs VER "
        "0.85 0.620 0.700 -- 0.000 Protect track position.",
        "8 — — — — — — [INCOMPLETE]",
        "9 — — — — — — [DNF]",
    ]
    assert scrollback.count("Gap Fwd") == 1
    assert scrollback.count("why this call changed") == 1
    assert "Pace mode" in scrollback and "Risk" in scrollback and "Branch" in scrollback

    digest = stream.getvalue()[closed_at:]
    assert "1 DNF" in digest and "1 incomplete" in digest
    for field in (
        "Run complete",
        "5 lap(s) · 2 OK · 1 error(s) · 1 DNF · 1 incomplete",
        "P3 → P2  +1",
        "STAY_OUT·1  PIT_NOW·1  DNF·1  ERROR·1",
        "pit 1  rag 1  radio alerts 2  radio src corpus/4r·2rcm",
        "final HARD/1  compound switches 1",
        "wallclock 6.0s",
        "avg/lap 1.2s",
        "best lap 88.125s  worst lap 89.375s",
        "LAP 6: RuntimeError: local inference failed",
        "Traceback",
    ):
        assert field in digest


def test_summary_never_calls_dnf_or_incomplete_laps_successful() -> None:
    stream = StringIO()
    console = Console(file=stream, width=120, force_terminal=False)
    summary = RunSummary()
    summary.record(laps.LapOutcome(1, "DNF"))
    summary.record(laps.LapOutcome(2, "INCOMPLETE"))

    summary.print(console, elapsed_s=0.0)

    output = stream.getvalue()
    assert "2 lap(s) · 0 OK · 0 error(s) · 1 DNF · 1 incomplete" in output
    assert "All 0 lap(s) OK" not in output


@pytest.mark.parametrize("height", [8, 24])
def test_offline_detail_stays_bounded_in_a_short_terminal(height):
    stream = StringIO()
    console = Console(
        file=stream,
        width=120,
        height=height,
        color_system=None,
        force_terminal=True,
        force_interactive=True,
        legacy_windows=False,
        _environ={"TERM": "xterm-256color"},
    )
    renderer = LapRenderer(console, lap_end=21, no_llm=True)
    outputs = {
        "pace_out": SimpleNamespace(lap_time_pred=88.7, reasoning="Long reasoning " * 70),
        "tire_out": None,
        "situation_out": None,
        "pit_out": None,
        "radio_out": None,
        "regulation_context": "",
    }
    with renderer:
        for lap in range(1, 21):
            outcome = laps.LapOutcome(
                lap,
                "OK",
                laps.LapTelemetry("HARD", 2, 4, 89.0, 0.0, None),
                _recommendation("STAY_OUT"),
                outputs,
                elapsed_s=0.1,
            )
            renderer.render(outcome)
        stream.seek(0, 2)
        frame_start = stream.tell()
        renderer.start_lap(21)
        frame = _plain(stream.getvalue()[frame_start:]).lstrip("\n")
        assert len(frame.splitlines()) <= height
        assert "Lap 20" in frame and "lap 21 / 21" in frame
        assert "Lap 19" not in frame and "89.000" not in frame
    rendered = _plain(stream.getvalue())
    assert rendered.count("Gap Fwd") == 1
    assert "STAY_OUT·PUSH" not in rendered and "Pace mode" not in rendered
    assert "Rival" not in rendered
    assert len(re.findall(r"^\s*\d+\s+HARD\s+2\s+4\s+89\.000", rendered, re.M)) == 20
