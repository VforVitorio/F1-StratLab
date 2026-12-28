"""Verify the Arcade request reaches the selected inference profile (#1155).

Stub race-state construction and model inference. Exercise the real connector
step, provider selection, pipeline wrapper and decision serialization.
"""

from __future__ import annotations

import os
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pandas as pd
import pytest

pytest.importorskip("arcade", reason="the arcade replay is an optional surface")

from src.arcade.strategy import SimConnector, SimulateRequestDTO, StrategyState  # noqa: E402
from src.f1_strat_manager.provider import ProviderError  # noqa: E402


@pytest.fixture
def pipeline_module(monkeypatch):
    """Load the real Arcade delegate with only the expensive engine import stubbed."""
    engine = ModuleType("src.strategy.inference.engine")

    def unexpected_inference(*args, **kwargs):
        pytest.fail("The test must supply its local inference double")

    engine.run_lap = unexpected_inference
    name = "src.arcade.strategy_pipeline"
    source = Path(__file__).resolve().parents[2] / "src/arcade/strategy_pipeline.py"
    spec = spec_from_file_location(name, source)
    module = module_from_spec(spec)
    with monkeypatch.context() as imports:
        imports.setitem(sys.modules, engine.__name__, engine)
        spec.loader.exec_module(module)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _connector(no_llm: bool) -> SimConnector:
    """A `SimConnector` whose request carries `no_llm`, nothing else exercised."""
    request = SimulateRequestDTO(
        year=2025, gp="Lusail", driver="NOR", team="McLaren", no_llm=no_llm, provider="openai"
    )
    return SimConnector(request=request, state=StrategyState())


def _fake_race_state() -> SimpleNamespace:
    """Just enough fields for the real, unpatched `_build_decision` to read back."""
    return SimpleNamespace(lap=1, compound="MEDIUM", tyre_life=5, position=3, gap_ahead_s=1.2)


def _fake_run_lap(captured: dict[str, Any]):
    """A `run_lap` stand-in that records `profile` and returns a minimal, valid triple.

    Signature mirrors the real `run_lap` exactly (`race_state, laps_df, lap_state,
    *, profile, return_agent_outputs, memory`) so a caller that drifts its call
    shape fails here instead of at the real boundary.
    """

    def run_lap(
        race_state, laps_df, lap_state, *, profile="rich", return_agent_outputs=True, memory=None
    ):
        captured["profile"] = profile
        captured["memory"] = memory
        captured["provider"] = os.getenv("F1_LLM_PROVIDER")
        rec = SimpleNamespace(
            action="STAY_OUT",
            confidence=0.5,
            reasoning="",
            scenario_scores={},
            pace_mode=None,
            risk_posture=None,
            pit_lap_target=None,
            compound_next=None,
            undercut_target=None,
            contingencies=None,
            key_risks=None,
        )
        return rec, {}, {"total": 0.0}

    return run_lap


@pytest.mark.parametrize("no_llm, expected_profile", [(True, "no-llm"), (False, "rich")])
def test_the_request_reaches_run_lap_as_the_matching_profile(
    monkeypatch, caplog, pipeline_module, no_llm, expected_profile
):
    """`no_llm=True/False` on the request must reach `run_lap` as `profile="no-llm"`/`"rich"`.

    Drives the real `_step_once` end to end. `race_state_for_lap` is stubbed
    because race-state construction is not the wire under test here (it has
    its own coverage elsewhere); `run_lap` is stubbed because calling it for
    real needs model weights and, on the rich profile, an LLM client. Every
    hop between the two — `_step_once`, `run_strategy_pipeline`,
    `_build_decision` — is the real production code.
    """
    captured: dict[str, Any] = {}
    monkeypatch.setattr(pipeline_module, "run_lap", _fake_run_lap(captured))
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_STRAT_PROFILE", "rich")

    connector = _connector(no_llm)
    monkeypatch.setattr(
        "src.arcade.strategy_context.race_state_for_lap", lambda *_args: _fake_race_state()
    )

    with caplog.at_level("DEBUG", logger=pipeline_module.__name__):
        connector._step_once(
            pd.DataFrame(), {"lap_number": 1, "driver": {"lap_time_s": 90.0}}, ([], [])
        )

    decision = connector._state.snapshot_dict()["latest"]
    assert (decision["lap_number"], decision["action"], decision["lap_time_s"]) == (
        1,
        "STAY_OUT",
        90.0,
    )
    assert "lap 1 pipeline stages: total=0.000s" in caplog.messages

    assert captured.get("profile") == expected_profile, (
        f"no_llm={no_llm} on the request reached run_lap as "
        f"profile={captured.get('profile')!r}, expected {expected_profile!r} — "
        f"the flag is dropped somewhere between the request and run_lap"
    )
    assert captured["provider"] == ("lmstudio" if no_llm else "openai")
    assert os.getenv("F1_LLM_PROVIDER") == "lmstudio"


def test_run_strategy_pipeline_uses_configured_provider_for_rich_profile(
    monkeypatch, pipeline_module
):
    monkeypatch.setenv("F1_STRAT_PROFILE", "rich")

    captured: dict[str, Any] = {}
    monkeypatch.setattr(pipeline_module, "run_lap", _fake_run_lap(captured))
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")

    pipeline_module.run_strategy_pipeline(_fake_race_state(), pd.DataFrame(), {"lap_number": 1})

    assert captured["profile"] == "rich"
    assert captured["provider"] == "lmstudio"


def test_programmatic_pipeline_missing_provider_fails_before_inference(
    monkeypatch, pipeline_module
):

    captured: dict[str, Any] = {}
    monkeypatch.setattr(pipeline_module, "run_lap", _fake_run_lap(captured))
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)

    with pytest.raises(ProviderError, match="F1_LLM_PROVIDER"):
        pipeline_module.run_strategy_pipeline(_fake_race_state(), pd.DataFrame())
    assert captured == {}


def test_pipeline_restores_provider_on_inference_failure(monkeypatch, pipeline_module):

    def fail(*args, **kwargs):
        assert os.getenv("F1_LLM_PROVIDER") == "openai"
        raise RuntimeError("inference failed")

    monkeypatch.setattr(pipeline_module, "run_lap", fail)
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)

    with pytest.raises(RuntimeError, match="inference failed"):
        pipeline_module.run_strategy_pipeline(_fake_race_state(), pd.DataFrame(), provider="openai")
    assert "F1_LLM_PROVIDER" not in os.environ
