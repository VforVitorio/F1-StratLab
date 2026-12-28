"""Reject stale N28 targets and liveness violations in final assembly."""

from __future__ import annotations

from itertools import islice
from pathlib import Path

import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

ROOT = Path(__file__).resolve().parents[2]
RACE_DIR = ROOT / "data/raw/2025/Lusail"

# N28 construction needs the evaluation holdout as well as local models.
_HAS_UNDERCUT_HOLDOUT = (
    ROOT / "data" / "processed" / "undercut_labeled" / "undercut_clean.parquet"
).exists()

pytestmark = pytest.mark.skipif(
    not (_HAS_MODELS and _HAS_UNDERCUT_HOLDOUT and (RACE_DIR / "laps.parquet").exists()),
    reason="needs data/models/, undercut_clean.parquet and the raw Lusail parquet "
    "(data/ comes from HF, not git)",
)


@pytest.fixture(scope="module")
def lap_50():
    from src.simulation.replay_engine import RaceReplayEngine

    replay = RaceReplayEngine(RACE_DIR, driver_code="NOR", team="McLaren")
    return next(islice(replay.replay(), 49, 50))


@pytest.fixture(scope="module")
def agent_at_lap_50(lap_50):
    from src.agents.pit_strategy_agent import PitStrategyAgent

    agent = PitStrategyAgent()
    agent.laps_df = pd.read_parquet(RACE_DIR / "laps.parquet")
    agent.laps_df["LapNumber"] = agent.laps_df["LapNumber"].astype(int)
    agent.session_meta = {"gp_name": "Lusail", "year": 2025, "total_laps": 57, "team_lookup": {}}
    agent._live_drivers = {r["driver"] for r in lap_50["rivals"] if r.get("driver")} | {"NOR"}
    return agent


@pytest.mark.parametrize("target", ["HUL", "BEA"])
def test_undercut_features_refuse_a_car_that_is_not_racing(agent_at_lap_50, target):
    """Refuse, do not default. A number here reads as a finding."""
    assert target not in agent_at_lap_50._live_drivers
    assert agent_at_lap_50._build_undercut_features("NOR", target, 50) is None


def test_a_live_rival_still_scores(agent_at_lap_50):
    """The guard must not buy safety by refusing everything."""
    assert "PIA" in agent_at_lap_50._live_drivers
    features = agent_at_lap_50._build_undercut_features("NOR", "PIA", 50)
    assert features is not None
    assert not pd.isna(features["pos_gap"].iloc[0])


def test_the_orchestrator_llm_cannot_ship_a_retired_undercut_target(lap_50):
    from src.agents.strategy_orchestrator import _assemble_recommendation, _live_drivers_from
    from src.strategy.inference.no_llm import _deterministic_synthesis

    live = _live_drivers_from(lap_50)
    mc_results = {"UNDERCUT": {"score": 0.4}}

    # HUL crashed on lap 7. The LLM names him anyway.
    synthesis = _deterministic_synthesis("UNDERCUT", None)
    synthesis.undercut_target = "HUL"
    rec = _assemble_recommendation(synthesis, None, mc_results, "", live_drivers=live)
    assert rec.undercut_target is None, "a car that crashed 43 laps ago reached the pit wall"

    # A car that is racing survives.
    synthesis_live = _deterministic_synthesis("UNDERCUT", None)
    synthesis_live.undercut_target = "PIA"
    rec_live = _assemble_recommendation(synthesis_live, None, mc_results, "", live_drivers=live)
    assert rec_live.undercut_target == "PIA"
