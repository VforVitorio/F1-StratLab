"""Unknown circuit names keep the training-time cluster sentinel."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.conftest import HAS_TIRE_MODELS


def test_pace_unknown_circuit_does_not_become_a_real_cluster(tmp_path):
    """N06's categorical encoding must preserve -1 for an unresolved circuit."""
    import pandas as pd

    from src.agents.pace_agent import PaceAgent

    for year, label in ((2023, 3), (2025, 1)):
        pd.DataFrame(
            {"GP_Name": ["Barcelona"], "Cluster": [label], "mean_sector_speed": [None]}
        ).to_parquet(tmp_path / f"laps_featured_{year}.parquet")
    agent = object.__new__(PaceAgent)
    agent.compound_id = {"SOFT": 1}
    _, agent.circuit_cluster = agent._load_circuit_maps(tmp_path)
    agent.team_id = {"McLaren": 4}

    assert agent._encode_categorical("SOFT", "McLaren", "Unknown GP")[2] == -1
    assert agent._encode_categorical("SOFT", "McLaren", "Spanish Grand Prix", 2023)[2] == 3
    assert agent._encode_categorical("SOFT", "McLaren", "Barcelona", 2024)[2] == -1
    assert agent._encode_categorical("SOFT", "McLaren", "Barcelona", 2025)[2] == 1


@pytest.mark.data
@pytest.mark.skipif(not HAS_TIRE_MODELS, reason="tire model artefacts absent")
def test_tire_unknown_circuit_preserves_the_explicit_fallback():
    """N26's resolver lets its caller choose the non-trained fallback."""
    from src.agents.tire_agent import TireAgentConfig

    config = object.__new__(TireAgentConfig)
    config.circuit_cluster_map = {"Monaco": 2}

    assert config.cluster_for("Unknown GP", -1) == -1


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_tire_adapters_pass_the_unknown_sentinel(monkeypatch):
    """Both N26 adapters must pass -1 and a zero cluster mean for an unknown circuit."""
    import pandas as pd

    from src.agents.tire_agent import TireAgent, TireAgentConfig

    agent = object.__new__(TireAgent)
    config = object.__new__(TireAgentConfig)
    config.circuit_cluster_map = {"Lusail": 2}
    config.team_id_map = {}
    agent.cfg = config
    laps = pd.DataFrame()
    session = SimpleNamespace(laps=laps, weather_data=pd.DataFrame(), total_laps=57)
    raw = {"session": session, "driver": "NOR", "compound_id": "C3", "tyre_life": 5}
    replay = {"driver": {"compound": "C3", "tyre_life": 5}, "lap_number": 5}
    monkeypatch.setattr(
        agent,
        "_run_core",
        lambda *_: (agent.session_meta["cluster_id"], agent.session_meta["cluster_mean_lap_s"]),
    )
    expected_mean = TireAgentConfig._TRAINED_CLUSTER_MEAN_LAP_S[2]

    assert agent.run({**raw, "gp_name": "Lusail"}) == (2, expected_mean)
    assert agent.run({**raw, "gp_name": "Unknown GP"}) == (-1, 0.0)
    replay["session_meta"] = {"driver": "NOR", "gp_name": "Lusail"}
    assert agent.run_from_state(replay, laps) == (2, expected_mean)
    replay["session_meta"]["gp_name"] = "Unknown GP"
    assert agent.run_from_state(replay, laps) == (-1, 0.0)
