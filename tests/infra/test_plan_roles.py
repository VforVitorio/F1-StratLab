"""Verify role-specific ChatGPT model selection from explicit environment values."""

import pytest

from src.f1_strat_manager.plan_selection import (
    PlanSelection,
    PlanSelectionError,
    require_plan_selection,
)


def test_orchestrator_selection_uses_its_configured_model_and_effort():
    selection = PlanSelection("a" * 64, "chat-model", "low", "orchestrator-model", "high")
    assert selection.for_orchestrator() == PlanSelection("a" * 64, "orchestrator-model", "high")


def test_orchestrator_selection_falls_back_to_the_single_model():
    selection = PlanSelection("a" * 64, "chat-model", "low")
    assert selection.for_orchestrator() == PlanSelection("a" * 64, "chat-model", "low")


def test_environment_selection_reads_chat_and_orchestrator_roles(monkeypatch):
    for key, value in {
        "F1_CHATGPT_CONNECTION_ID": "a" * 64,
        "F1_CHATGPT_MODEL": "chat-model",
        "F1_CHATGPT_EFFORT": "low",
        "F1_CHATGPT_ORCHESTRATOR_MODEL": "orchestrator-model",
        "F1_CHATGPT_ORCHESTRATOR_EFFORT": "high",
    }.items():
        monkeypatch.setenv(key, value)
    selection = require_plan_selection()
    assert selection == PlanSelection("a" * 64, "chat-model", "low", "orchestrator-model", "high")


@pytest.mark.parametrize("effort", ["invalid", "extreme"])
def test_invalid_effort_is_rejected(effort):
    with pytest.raises(PlanSelectionError):
        PlanSelection("a" * 64, "chat-model", effort)
