"""Verify N28's replay cutoff using local fixtures and deterministic model doubles."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.agents import pit_strategy_agent as pit


def _write_stops(root, year, lap, physical_seconds):
    path = root / "raw" / str(year) / "Lusail" / "pitstops.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pit_in = pd.Timedelta(seconds=90 * lap)
    pit_out = pit_in + pd.Timedelta(seconds=20 + physical_seconds)
    pd.DataFrame(
        {
            "Driver": ["NOR", "NOR"],
            "Team": ["McLaren", "McLaren"],
            "LapNumber": [lap, lap + 1],
            "PitInTime": [pit_in, pd.NaT],
            "PitOutTime": [pd.NaT, pit_out],
            "TyreLife": [10, 1],
        }
    ).to_parquet(path, index=False)


@pytest.fixture
def pit_assets(tmp_path, monkeypatch):
    models = tmp_path / "models" / "pit_prediction"
    models.mkdir(parents=True)
    labels_path = tmp_path / "processed" / "undercut_labeled" / "undercut_clean.parquet"
    labels_path.parent.mkdir(parents=True)
    (models / "model_config.json").write_text(
        json.dumps(
            {
                "features": ["tyre_life_in", "team_year_median"],
                "circuit_traversal_lookup": {"Qatar Grand Prix": 20.0},
                "label_encoder_classes": {"team": ["McLaren"]},
            }
        ),
        encoding="utf-8",
    )
    (models / "model_config_undercut_v1.json").write_text(
        json.dumps(
            {
                "features": [
                    "pos_gap",
                    "tyre_life_diff",
                    "circuit_undercut_rate",
                    "team_x_undercut_rate",
                ],
                "best_threshold": 0.5,
                "dry_compounds": ["SOFT", "MEDIUM", "HARD"],
            }
        ),
        encoding="utf-8",
    )
    labels = pd.DataFrame(
        [
            (2023, "Qatar Grand Prix", "McLaren", 1),
            (2024, "Qatar Grand Prix", "Ferrari", 0),
            (2024, "Bahrain Grand Prix", "McLaren", 0),
            (2024, "Bahrain Grand Prix", "McLaren", 0),
            (2025, "Qatar Grand Prix", "McLaren", 1),
            (2026, "Qatar Grand Prix", "McLaren", 1),
        ],
        columns=["Year", "GP_Name", "Team_X", "undercut_success"],
    )
    labels.to_parquet(labels_path, index=False)
    _write_stops(tmp_path, 2023, 10, 2.4)
    _write_stops(tmp_path, 2024, 10, 3.2)
    _write_stops(tmp_path, 2025, 40, 4.1)

    def load_model(path):
        if path.name.startswith("hist_pit"):
            return SimpleNamespace(predict=lambda frame: frame["team_year_median"].to_numpy())
        if path.name.startswith("calibrator"):
            return SimpleNamespace(
                predict_proba=lambda values: np.column_stack((1 - values, values))
            )

        def undercut_proba(frame):
            probability = (frame["circuit_undercut_rate"] + frame["team_x_undercut_rate"]) / 2
            return np.column_stack((1 - probability, probability))

        return SimpleNamespace(predict_proba=undercut_proba)

    monkeypatch.setattr(pit, "_DATA_ROOT", tmp_path)
    monkeypatch.setattr(pit, "_MODELS", models.parent)
    monkeypatch.setattr(pit, "_PROCESSED", labels_path.parent.parent)
    monkeypatch.setattr(pit, "_AGENTS", tmp_path / "agents")
    monkeypatch.setattr(pit.joblib, "load", load_model)
    return labels_path


@pytest.fixture
def replay_inputs():
    state = {
        "lap_number": 2,
        "driver": {"position": 2, "compound": "MEDIUM"},
        "session_meta": {
            "year": 2025,
            "gp_name": "Lusail",
            "driver": "NOR",
            "team": "McLaren",
            "total_laps": 57,
        },
        "rivals": [{"position": 1, "driver": "VER", "team": "Red Bull Racing"}],
    }
    frame = pd.DataFrame(
        [
            ("NOR", 2, 2, 2, "MEDIUM"),
            ("VER", 2, 1, 2, "MEDIUM"),
            ("NOR", 3, 2, 3, "MEDIUM"),
            ("VER", 3, 1, 3, "MEDIUM"),
            ("NOR", 5, 2, 5, "MEDIUM"),
            ("VER", 5, 1, 5, "MEDIUM"),
        ],
        columns=["Driver", "LapNumber", "Position", "TyreLife", "Compound"],
    )
    return state, frame


def _duration(agent, lap):
    return agent._tools[0].invoke(
        {
            "driver": "NOR",
            "lap_number": lap,
            "compound": "HARD",
            "compound_change": True,
            "under_sc": False,
        }
    )


def _undercut(agent, lap):
    return agent._tools[1].invoke({"driver_x": "NOR", "driver_y": "VER", "lap_number": lap})


def test_future_labels_cannot_change_n16(pit_assets, replay_inputs):
    state, frame = replay_inputs
    agent = pit.PitStrategyAgent()
    baseline = agent.run_direct_from_state(state, frame)
    tool_baseline = _undercut(agent, 2)
    assert baseline.undercut_prob == 0.417
    assert agent.cfg.undercut_rate_for("Qatar Grand Prix", 2025) == 0.5

    labels = pd.read_parquet(pit_assets)
    labels.loc[labels["Year"] >= 2025, "undercut_success"] = 0
    labels.to_parquet(pit_assets, index=False)
    restarted = pit.PitStrategyAgent()
    assert restarted.run_direct_from_state(state, frame) == baseline
    assert _undercut(restarted, 2) == tool_baseline

    first_season = {**state, "session_meta": {**state["session_meta"], "year": 2023}}
    assert restarted.run_direct_from_state(first_season, frame).undercut_prob == 0.38
    next_season = {**state, "session_meta": {**state["session_meta"], "year": 2026}}
    assert restarted.run_direct_from_state(next_season, frame).undercut_prob == 0.292


def test_future_stops_cannot_change_n15(pit_assets, replay_inputs):
    state, frame = replay_inputs
    agent = pit.PitStrategyAgent()
    baseline = agent.run_direct_from_state(state, frame)
    tool_baseline = _duration(agent, 2)
    assert baseline.stop_duration_p50 == 3.2

    root = pit_assets.parents[2]
    _write_stops(root, 2025, 40, 2.0)
    _write_stops(root, 2026, 40, 4.5)
    restarted = pit.PitStrategyAgent()
    assert restarted.run_direct_from_state(state, frame) == baseline
    assert _duration(restarted, 2) == tool_baseline

    first_season = {**state, "session_meta": {**state["session_meta"], "year": 2023}}
    assert restarted.run_direct_from_state(first_season, frame).stop_duration_p50 == 2.8
    next_season = {**state, "session_meta": {**state["session_meta"], "year": 2026}}
    assert restarted.run_direct_from_state(next_season, frame).stop_duration_p50 == 2.0


def test_lap_cutoff_applies_to_direct_tools_and_survives_a_seek(pit_assets, replay_inputs):
    state, frame = replay_inputs
    agent = pit.PitStrategyAgent()
    opening_state = {**state, "lap_number": 1}
    missing = agent.run_direct_from_state(opening_state, frame)
    assert (missing.stop_duration_p50, missing.undercut_prob) == (0.0, None)
    assert "N/A" in _duration(agent, 1)
    assert "N/A" in _undercut(agent, 1)
    assert agent.run_direct_from_state(opening_state, pd.DataFrame()) == missing

    baseline = agent.run_direct_from_state(state, frame)
    assert "REFUSED" in _duration(agent, 3)
    assert "REFUSED" in _undercut(agent, 3)
    assert agent._get_lap_row("NOR", 3) is None
    assert agent.run_direct_from_state(state, frame.loc[frame.LapNumber <= 2]) == baseline

    agent.run_direct_from_state({**state, "lap_number": 4}, frame)
    assert agent._get_lap_row("NOR", 4)["LapNumber"] == 3
    assert "physical_stop" in _duration(agent, 4)
    assert agent.run_direct_from_state(state, frame) == baseline
    assert "REFUSED" in _duration(agent, 3)


def test_fastf1_adapter_binds_tools_to_the_decision_lap(pit_assets, replay_inputs, monkeypatch):
    _, frame = replay_inputs
    frame["Team"] = [
        "McLaren",
        "Red Bull Racing",
        "Unknown",
        "Red Bull Racing",
        "Unknown",
        "Red Bull Racing",
    ]
    session = SimpleNamespace(
        event={"EventName": "Qatar Grand Prix", "EventDate": pd.Timestamp(2025, 11, 30)},
        laps=SimpleNamespace(pick_accurate=lambda: frame),
        total_laps=57,
    )
    agent = pit.PitStrategyAgent()

    def run_tools(driver, lap, *args, **kwargs):
        assert agent.session_meta["total_laps"] == 57
        assert "P50=3.20s" in _duration(agent, lap)
        assert "P(undercut_success)=0.417" in _undercut(agent, lap)
        assert "REFUSED" in _duration(agent, lap + 1)
        assert "REFUSED" in _undercut(agent, lap + 1)

    monkeypatch.setattr(agent, "_run_core", run_tools)
    agent.run({"session": session, "driver": "NOR", "lap_number": 2})
