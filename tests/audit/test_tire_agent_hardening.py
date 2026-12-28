"""N26 keeps signed degradation and refuses requests for retired cars."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

ROOT = Path(__file__).parent.parent.parent
RACE_DIR = ROOT / "data" / "raw" / "2024" / "Austin"
_HAS_RACE_DATA = (RACE_DIR / "laps.parquet").exists()


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_parse_tool_outputs_matches_a_negative_degradation_rate():
    """The regex must accept a leading minus, not just `[\\d.]+`."""
    from src.agents.tire_agent import _parse_tool_outputs

    message = SimpleNamespace(
        content=(
            "Driver NOR | Compound C2 | TyreLife 12\n"
            "Cumulative degradation: -1.200 s | Degradation rate: -0.05 s/lap"
        )
    )

    parsed = _parse_tool_outputs([message])

    assert parsed["deg_rate"] == -0.05


@pytest.fixture(scope="module")
def austin_lap_30():
    if not (_HAS_MODELS and _HAS_RACE_DATA):
        pytest.skip("requires local N26 weights and Austin 2024 laps")

    from src.simulation.replay_engine import RaceReplayEngine

    replay = RaceReplayEngine(RACE_DIR, driver_code="NOR", team="McLaren", interval_seconds=0)
    return replay.rsm.get_lap_state(30), pd.read_parquet(RACE_DIR / "laps.parquet")


@pytest.fixture
def tire_agent_at_austin_lap_30(austin_lap_30, monkeypatch):
    from src.agents.tire_agent import TireAgent, TireAgentConfig

    lap_state, laps = austin_lap_30
    monkeypatch.setattr(TireAgentConfig, "load_all_bundles", lambda _: {})
    agent = TireAgent()
    monkeypatch.setattr(agent, "_run_core", lambda *_: None)
    agent.run_from_state(lap_state, laps)
    return agent


@pytest.mark.parametrize("tool_name", ["predict_tire_deg_tool", "estimate_laps_to_cliff_tool"])
def test_tool_refuses_a_driver_not_on_track(tire_agent_at_austin_lap_30, tool_name):
    """Asking either LLM-facing tool about HAM at lap 30 must error, not compute.

    Before #476 this returned a confident-looking prediction (e.g.
    'P50: 21867.1') built from HAM's stale pre-crash laps instead of refusing.
    """
    agent = tire_agent_at_austin_lap_30
    tool = next(t for t in agent._tools if t.name == tool_name)

    result = tool.invoke({"driver": "HAM", "compound_id": "C2", "tyre_life": 10})

    assert result.startswith("error:")
    assert "'HAM' is not on track at lap 30" in result
    assert "NOR" in result  # the valid-drivers list should still name a real car


def test_a_live_driver_is_not_refused_by_the_guard(tire_agent_at_austin_lap_30):
    """The guard must not buy safety by refusing everyone — NOR must pass it."""
    assert tire_agent_at_austin_lap_30._validate_driver_on_track("NOR") is None
