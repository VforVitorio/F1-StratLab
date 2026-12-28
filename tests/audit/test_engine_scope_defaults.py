"""Scope a bare RaceState to one race and keep absent positions unknown."""

from typing import Any

import pandas as pd
import pytest


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_scope_laps_to_gp_resolves_requested_gp_before_default_build(monkeypatch):
    from src.agents.strategy_orchestrator import RaceState
    from src.strategy.inference import engine, no_llm

    laps = pd.DataFrame(
        {
            "GP_Name": ["Sakhir", "Lusail", "Lusail"],
            "Year": [2024, 2025, 2025],
            "Driver": ["PIA", "NOR", "NOR"],
            "LapNumber": [10, 10, 11],
            "Stint": [2, 1, 1],
            "Team": ["McLaren"] * 3,
        }
    )
    state = RaceState(
        driver="NOR",
        lap=10,
        total_laps=57,
        position=3,
        compound="MEDIUM",
        tyre_life=10,
        gap_ahead_s=1.0,
        pace_delta_s=0.0,
        air_temp=25.0,
        track_temp=35.0,
    )

    class ReachedTyreAdapter(Exception):
        pass

    def capture(context, observed):
        assert context["session_meta"]["gp_name"] == "Lusail"
        assert context["session_meta"]["year"] == 2025
        assert observed[["GP_Name", "Driver", "LapNumber"]].values.tolist() == [
            ["Lusail", "NOR", 10]
        ]
        raise ReachedTyreAdapter

    monkeypatch.setattr(no_llm, "run_pace_agent_from_state", lambda _: None)
    monkeypatch.setattr(no_llm, "_tire_no_llm", capture)
    with pytest.raises(ReachedTyreAdapter):
        engine.run_lap(state, laps, profile="no-llm")


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_situation_no_llm_skips_rival_lookup_when_position_is_none(monkeypatch):
    """F6: a missing ``position`` (RSM's ``None`` convention for an incomplete lap,
    #428) must not default to 20 — a rival sitting at position 19 would otherwise
    be wrongly picked as "the car ahead" purely because ``20 - 1 == 19``.

    Stubs ``run_from_state`` so the test never needs a real ``laps_df`` or GPU/CPU
    model inference — it only inspects which tools ``_situation_no_llm`` queued
    into the null tool-runner BEFORE ``run_from_state`` would have executed them.
    """
    from src.strategy.inference import no_llm

    agent = no_llm._get_situation_agent()
    captured: dict[str, Any] = {}

    def _fake_run_from_state(lap_state, laps_df):
        captured["tool_names"] = {tool.name for tool, _ in agent._react_agent._tool_calls}
        return None

    monkeypatch.setattr(agent, "run_from_state", _fake_run_from_state)

    sit_lap_state = {
        "session_meta": {"driver": "VER", "gp_name": "Lusail", "year": 2025},
        "driver": {"position": None, "compound": "MEDIUM", "tyre_life": 5},
        "lap_number": 10,
        "rivals": [{"driver": "HAM", "position": 19}],
    }

    no_llm._situation_no_llm(sit_lap_state, laps_df=None)

    assert "predict_sc_tool" in captured["tool_names"]
    assert "predict_overtake_tool" not in captured["tool_names"], (
        "position=None must skip the rival lookup, not resolve it via a position=20 default"
    )


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_build_race_state_fails_loudly_instead_of_defaulting_position():
    """Arcade must never fabricate a position for an incomplete lap."""
    from src.arcade.strategy_context import race_state_for_lap

    lap_state = {
        "driver": {"position": None, "lap_time_s": 90.0, "compound": "MEDIUM", "tyre_life": 5},
        "weather": {},
        "session_meta": {"total_laps": 57},
        "rivals": [],
        "lap_number": 10,
    }

    with pytest.raises(ValueError, match="position"):
        race_state_for_lap(lap_state, risk_tolerance=0.5, context=([], []))
