"""Verify optional replay pacing and trusted scheduled distances."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

_TOTAL_LAPS = 6


def _race_dir(tmp_path: Path) -> Path:
    rows = [
        {
            "Driver": "NOR",
            "DriverNumber": "4",
            "LapNumber": lap,
            "LapTime_s": 90.0,
            "LapTime": pd.Timedelta(seconds=90),
            "Time": pd.Timedelta(seconds=90 * lap),
            "TrackStatus": "1",
            "Position": 1,
            "Compound": "MEDIUM",
            "TyreLife": lap,
            "Stint": 1,
            "PitInTime": pd.NaT,
            "Team": "McLaren",
        }
        for lap in range(1, _TOTAL_LAPS + 1)
    ]
    race_dir = tmp_path / "Melbourne"
    race_dir.mkdir()
    pd.DataFrame(rows).to_parquet(race_dir / "laps.parquet")
    return race_dir


def _sleep_recorder(monkeypatch) -> list[float]:
    from types import SimpleNamespace

    from src.simulation import replay_engine

    slept: list[float] = []
    monkeypatch.setattr(replay_engine, "time", SimpleNamespace(sleep=slept.append))
    return slept


def test_the_default_engine_does_not_sleep_between_laps(tmp_path, monkeypatch):
    """Constructing without `interval_seconds` and draining the replay sleeps zero times."""
    from src.simulation.replay_engine import RaceReplayEngine

    slept = _sleep_recorder(monkeypatch)
    engine = RaceReplayEngine(_race_dir(tmp_path), driver_code="NOR", team="McLaren")

    emitted = list(engine.replay())

    assert len(emitted) == _TOTAL_LAPS, "the replay must still emit every lap"
    assert slept == [], (
        f"the default engine slept {sum(slept)} s across {len(slept)} calls; "
        "a caller that does not ask for pacing must not pay for it (#1202)"
    )


def test_a_caller_that_asks_for_pacing_still_gets_it(tmp_path, monkeypatch):
    """The recorder is not blind: an explicit interval sleeps once per lap."""
    from src.simulation.replay_engine import RaceReplayEngine

    slept = _sleep_recorder(monkeypatch)
    engine = RaceReplayEngine(
        _race_dir(tmp_path), driver_code="NOR", team="McLaren", interval_seconds=0.25
    )

    list(engine.replay())

    assert slept == [0.25] * _TOTAL_LAPS


@pytest.mark.parametrize(
    ("metadata", "explicit", "expected", "fuel"),
    [(10, None, 10, 0.9), (10, 12, 12, 0.9167), (True, None, _TOTAL_LAPS, None)],
)
def test_replay_uses_trusted_schedule_with_truncated_timing(
    tmp_path, metadata, explicit, expected, fuel
):
    from src.simulation.replay_engine import RaceReplayEngine

    race_dir = _race_dir(tmp_path)
    (race_dir / "metadata.json").write_text(
        json.dumps({"scheduled_laps": metadata}), encoding="utf-8"
    )
    replay = RaceReplayEngine(race_dir, "NOR", "McLaren", scheduled_laps=explicit)
    snapshots = list(replay.replay())

    assert len(snapshots) == _TOTAL_LAPS
    assert {state["session_meta"]["total_laps"] for state in snapshots} == {expected}
    assert snapshots[0]["driver"]["fuel_load"] == fuel


@pytest.mark.parametrize(
    ("module_path", "symbol"),
    [
        ("scripts.run_simulation_cli", "--interval"),
        ("src.simulation.__main__", "--interval"),
    ],
)
def test_the_interactive_clis_still_default_to_no_sleep(module_path, symbol):
    import ast
    import textwrap

    path = Path(__file__).parents[2] / (module_path.replace(".", "/") + ".py")
    tree = ast.parse(textwrap.dedent(path.read_text(encoding="utf-8")))

    defaults = [
        keyword.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and any(isinstance(arg, ast.Constant) and arg.value == symbol for arg in node.args)
        for keyword in node.keywords
        if keyword.arg == "default" and isinstance(keyword.value, ast.Constant)
    ]

    assert defaults == [0.0], f"{module_path} declares {symbol} with defaults {defaults}"
