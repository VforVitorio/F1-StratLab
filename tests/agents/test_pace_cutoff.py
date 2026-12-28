"""Pace reference laps must be available at the requested replay lap."""

import math

import pandas as pd
import pytest

from src.agents.pace_agent import PaceAgent


@pytest.fixture
def agent(tmp_path, monkeypatch):
    reference = pd.DataFrame(
        [
            ("Lusail", 2025, "MEDIUM", 2, 88.0),
            ("Lusail", 2025, "MEDIUM", 4, 90.0),
            ("Lusail", 2025, "MEDIUM", 9, 110.0),
            ("Lusail", 2025, "MEDIUM", 10, 112.0),
            ("Lusail", 2025, "SOFT", 4, 80.0),
            ("Lusail", 2023, "MEDIUM", 4, 70.0),
            ("Monza", 2025, "MEDIUM", 4, 60.0),
        ],
        columns=["GP_Name", "Year", "Compound", "LapNumber", "LapTime_s"],
    )
    reference.to_parquet(tmp_path / "laps_featured_2025.parquet")
    monkeypatch.setattr(PaceAgent, "_load_model", lambda *args: (None, ["Prev_LapTime"]))
    monkeypatch.setattr(PaceAgent, "_load_encoding_maps", lambda *args: ({}, {}))
    monkeypatch.setattr(PaceAgent, "_load_circuit_maps", lambda *args: ({}, {}))
    monkeypatch.setattr(PaceAgent, "_predict", lambda *args: 92.0)
    monkeypatch.setattr(PaceAgent, "_bootstrap_ci", lambda *args: (91.0, 93.0))
    return PaceAgent(processed_dir=tmp_path)


def state_at(lap, year=2025):
    return {
        "lap_number": lap,
        "driver": {"lap_number": lap, "compound": "MEDIUM", "prev_lap_time": 92.0},
        "session_meta": {"gp_name": "Qatar Grand Prix", "year": year, "total_laps": 57},
    }


def test_reference_is_scoped_to_cutoff_even_after_a_seek(agent, monkeypatch):
    earlier = agent.run_from_state(state_at(4))
    assert earlier.delta_vs_median == 3.0
    assert agent.run_from_state(state_at(9)).delta_vs_median == 2.0
    assert agent.run_from_state(state_at(4)) == earlier

    changed = agent.laps_ref.copy()
    future = changed["LapNumber"] > 4
    changed.loc[future, "LapTime_s"] = 150.0
    monkeypatch.setattr(agent, "laps_ref", changed)
    assert agent.run_from_state(state_at(4)) == earlier
    monkeypatch.setattr(agent, "laps_ref", changed.loc[~future])
    assert agent.run_from_state(state_at(4)) == earlier


@pytest.mark.parametrize("lap, year", [(1, 2025), (4, 2024)])
def test_no_median_when_the_requested_context_has_no_laps(agent, lap, year):
    result = agent.run_from_state(state_at(lap, year))
    assert result.lap_time_pred == 92.0
    assert math.isnan(result.delta_vs_median)


def test_absent_driver_does_not_inherit_the_medium_reference(agent):
    state = state_at(4)
    state["driver"] = {}
    result = agent.run_from_state(state)
    assert result.lap_time_pred == 92.0
    assert math.isnan(result.delta_vs_median)


def test_future_driver_snapshot_cannot_supply_history(agent):
    state = state_at(4)
    state["driver"]["lap_number"] = 5
    with pytest.raises(ValueError, match="driver state is ahead of the requested lap"):
        agent.run_from_state(state)
