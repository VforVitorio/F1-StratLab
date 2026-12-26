"""Verify that recommendation workers inherit the caller's plan selection."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pandas as pd

from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope, require_plan_selection


def test_from_state_workers_inherit_independent_plan_contexts(monkeypatch, plan_agent_artifacts):
    from src.agents import strategy_orchestrator as orchestrator

    ambient = PlanSelection("a" * 64, "ambient-model")
    selected = PlanSelection("b" * 64, "selected-model", "high")
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", ambient.connection_id)
    monkeypatch.setenv("F1_CHATGPT_MODEL", ambient.model)
    monkeypatch.delenv("F1_CHATGPT_EFFORT", raising=False)
    monkeypatch.delenv("F1_CHATGPT_ORCHESTRATOR_MODEL", raising=False)
    monkeypatch.delenv("F1_CHATGPT_ORCHESTRATOR_EFFORT", raising=False)
    workers = Barrier(2)

    def observe_selection(*_):
        workers.wait(timeout=5)
        return require_plan_selection()

    monkeypatch.setattr(orchestrator, "run_pace_agent_from_state", observe_selection)
    monkeypatch.setattr(orchestrator, "run_race_situation_agent_from_state", observe_selection)
    monkeypatch.setattr(orchestrator, "run_tire_agent_from_state", lambda *_: "tire")
    monkeypatch.setattr(orchestrator, "run_radio_agent_from_state", lambda *_: "radio")

    state = SimpleNamespace(lap=1, radio_msgs=[], rcm_events=[])

    def recommend():
        with plan_scope(selected):
            return orchestrator._run_always_on_agents_from_state(state, pd.DataFrame(), {})

    with ThreadPoolExecutor(max_workers=1) as backend:
        assert backend.submit(recommend).result() == (selected, "tire", selected, "radio")
        assert backend.submit(require_plan_selection).result() == ambient
