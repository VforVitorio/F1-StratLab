"""Exercise the actual rich engine with the same doubles as CLI parity."""

from __future__ import annotations

import dataclasses
import math
import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from rich_doubles import ARTICLE, PASSAGE, REGULATION, RichEvidence, install_rich_doubles

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ("engine", "malformed")


def test_rich_provider_doubles(tmp_path: Path) -> None:
    """Run the guarded engine and malformed call checks in a single clean process."""
    env = {
        **os.environ,
        "F1_STRAT_DATA_ROOT": str(tmp_path),
        "F1_STRAT_OFFLINE": "1",
        "F1_STRAT_NO_FIRST_RUN": "1",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "PYTHONHASHSEED": "42",
        "F1_STRAT_PARALLEL_AGENTS": "1",
        "F1_LLM_PROVIDER": "openai",
        "OPENAI_BASE_URL": "",
        "OPENAI_API_BASE": "",
    }
    env.pop("OPENAI_API_KEY", None)
    child = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve())],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert child.returncode == 0, f"{child.stdout}\n{child.stderr}"
    markers = [line for line in child.stdout.splitlines() if line.startswith("rich doubles:")]
    assert markers == [f"rich doubles: {check} passed" for check in CHECKS]


def _config_without_weights(cls: type | None = None, **kwargs: object):
    """Apply the existing engine test pattern to the two import-time model loaders."""
    if cls is None:
        return lambda candidate: _config_without_weights(candidate, **kwargs)
    key = cls.__module__, cls.__name__
    if key == ("src.agents.tire_agent", "TireAgentConfig"):

        def tire_config(self):
            self.circuit_cluster_map = {}
            self.cliff_pit_soon_by_cluster = {}
            self.cliff_monitor_by_cluster = {}
            self.cliff_overrides_by_gp = {}

        cls.__post_init__ = tire_config
    elif key == ("src.agents.race_situation_agent", "RaceSituationConfig"):
        cls.__post_init__ = lambda self: None
    return _DATACLASS(cls, **kwargs)


_DATACLASS = dataclasses.dataclass


def _exercise_engine() -> list[dict]:
    import pandas as pd

    from src.agents import strategy_orchestrator as orchestrator
    from src.agents.pace_agent import PaceOutput
    from src.strategy.inference import engine
    from src.strategy.inference.decision_memory import DecisionMemory

    frame = pd.DataFrame(
        [
            {"Driver": "NOR", "LapNumber": lap, "GP_Name": "Melbourne", "Year": 2025, "Stint": 1}
            for lap in (5, 6, 7)
        ]
    )
    recommendations = []
    memory = DecisionMemory()
    # The shared doubles preserve the real N25. Only this weightless test replaces it.
    pace = PaceOutput(95.0, 0.2, 0.3, 94.0, 96.0, "Local pace fixture.")
    with patch("src.agents.pace_agent.run_pace_agent_from_state", return_value=pace) as n25:
        for lap, expected_action in ((5, "STAY_OUT"), (6, "PIT_NOW"), (7, "STAY_OUT")):
            state = orchestrator.RaceState(
                driver="NOR",
                lap=lap,
                total_laps=57,
                position=2,
                compound="MEDIUM",
                tyre_life=lap,
                gap_ahead_s=None,
                pace_delta_s=0.2,
                air_temp=28.0,
                track_temp=35.0,
            )
            rec, outputs, _ = engine.run_lap(state, frame, profile="rich", memory=memory)
            assert isinstance(rec, orchestrator.StrategyRecommendation)
            assert rec.action == expected_action
            assert rec.regulation_context == (REGULATION if lap == 6 else "")
            assert rec.pit_lap_target == (6 if lap == 6 else None)
            assert rec.compound_next == ("HARD" if lap == 6 else None)
            assert set(rec.scenario_scores) == {"STAY_OUT", "PIT_NOW", "UNDERCUT", "OVERCUT"}
            assert all(math.isfinite(cell["score"]) for cell in rec.scenario_scores.values())
            assert outputs is not None
            assert set(outputs["active"]) == ({"N28", "N30"} if lap == 6 else set())
            memory.record(lap, rec)
            recommendations.append(rec.model_dump())
        assert n25.call_count == 3
    return recommendations


def _check_evidence(evidence: RichEvidence) -> None:
    from src.agents.pit_strategy_agent import PitStrategyOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.rag_agent import RegulationContext
    from src.agents.strategy_orchestrator import _LLMSynthesis
    from src.agents.tire_agent import TireOutput

    expected = {(lap, role): 1 for lap in (5, 6, 7) for role in ("N26", "N27", "N29", "N31")}
    assert evidence.counts == {**expected, (6, "N28"): 1, (6, "N30"): 1}
    output_types = {
        "N26": TireOutput,
        "N27": RaceSituationOutput,
        "N28": PitStrategyOutput,
        "N29": RadioOutput,
        "N30": RegulationContext,
        "N31": _LLMSynthesis,
    }
    for call in evidence.calls:
        assert isinstance(call.output, output_types[call.role])
        if call.role == "N30":
            assert call.request is not None and "Safety Car" in call.request
        if call.role != "N31":
            continue
        prompt = call.request
        assert prompt is not None
        assert f"Driver: NOR | Lap: {call.lap}/57" in prompt
        assert "Local pace fixture." in prompt
        assert f"Tire fixture for lap {call.lap}." in prompt
        assert f"Situation fixture for lap {call.lap}." in prompt
        assert f"Radio fixture for lap {call.lap}." in prompt
        assert "MONTE CARLO SCENARIO SCORES" in prompt
        assert ("DECISION MEMORY (your own previous calls this race)" in prompt) == (call.lap > 5)
        for text in (REGULATION, ARTICLE, PASSAGE, "Pit fixture for lap 6."):
            assert (text in prompt) == (call.lap == 6)
    assert not evidence.client_attempts
    assert not evidence.network_attempts
    assert not evidence.unexpected_calls


def _check_guards() -> None:
    import openai
    from langchain_openai import ChatOpenAI

    original_client_init = ChatOpenAI.__init__
    original_openai_init = openai.OpenAI.__init__
    original_async_openai_init = openai.AsyncOpenAI.__init__
    original_getaddrinfo = socket.getaddrinfo
    with pytest.raises(
        AssertionError,
        match="blocked clients=.*ChatOpenAI.*OpenAI.*AsyncOpenAI.*network=.*getaddrinfo",
    ):
        with install_rich_doubles():
            with pytest.raises(AssertionError, match="blocked ChatOpenAI"):
                ChatOpenAI()
            with pytest.raises(AssertionError, match="blocked OpenAI"):
                openai.OpenAI()
            with pytest.raises(AssertionError, match="blocked AsyncOpenAI"):
                openai.AsyncOpenAI()
            with pytest.raises(AssertionError, match="blocked getaddrinfo"):
                socket.getaddrinfo("localhost", 80)
    assert ChatOpenAI.__init__ is original_client_init
    assert openai.OpenAI.__init__ is original_openai_init
    assert openai.AsyncOpenAI.__init__ is original_async_openai_init
    assert socket.getaddrinfo is original_getaddrinfo


def _check_malformed_calls() -> None:
    from src.agents import strategy_orchestrator as orchestrator
    from src.strategy.inference import engine

    cases = (
        (
            "N26",
            "run_tire_agent_from_state",
            ({"lap_number": 6, "driver": {"tyre_life": 6}}, None),
            KeyError,
        ),
        (
            "N26",
            "run_tire_agent_from_state",
            (
                {
                    "lap_number": 6,
                    "driver": {"compound": "MEDIUM", "tyre_life": "6"},
                    "session_meta": {"gp_name": "Melbourne"},
                },
                None,
            ),
            TypeError,
        ),
        ("N27", "run_race_situation_agent_from_state", (None, None), AttributeError),
        ("N27", "run_race_situation_agent_from_state", ({"lap_number": 6.0}, None), AssertionError),
        ("N28", "run_pit_strategy_agent_from_state", ({"lap_number": 5}, None), AssertionError),
        ("N29", "run_radio_agent_from_state", ({}, None), AssertionError),
        ("N30", "run_rag_agent", (None, 2025), TypeError),
        ("N30", "run_rag_agent", ("Safety Car", 2025.0), AssertionError),
        ("N31", "invoke", (None,), TypeError),
    )
    for role, name, args, error in cases:
        with pytest.raises(AssertionError, match="Rich doubles blocked"):
            with install_rich_doubles() as evidence:
                seeded_lap = role in ("N30", "N31")
                if seeded_lap:
                    orchestrator.run_radio_agent_from_state({"lap": 6}, None)
                double = (
                    engine._get_orchestrator_llm().invoke
                    if role == "N31"
                    else getattr(orchestrator, name)
                )
                with pytest.raises(error):
                    double(*args)
        assert evidence.attempted_roles == (["N29", role] if seeded_lap else [role])
        assert evidence.counts == ({(6, "N29"): 1} if seeded_lap else {})
        assert len(evidence.unexpected_calls) == 1
        assert evidence.unexpected_calls[0].startswith(f"{role} {error.__name__}:")
        assert not evidence.client_attempts
        assert not evidence.network_attempts


def _check_engine_replay() -> None:
    from src.agents import strategy_orchestrator as orchestrator
    from src.strategy.inference import engine

    with install_rich_doubles() as first:
        first_recommendations = _exercise_engine()
    _check_evidence(first)
    assert engine._get_orchestrator_llm is orchestrator._get_orchestrator_llm
    with install_rich_doubles() as second:
        assert _exercise_engine() == first_recommendations
    _check_evidence(second)
    assert second.calls == first.calls
    assert engine._get_orchestrator_llm is orchestrator._get_orchestrator_llm
    _check_guards()


def _child(checks: tuple[str, ...] = CHECKS) -> None:
    sys.path.insert(0, str(ROOT))
    assert "src.strategy.inference.engine" not in sys.modules
    # Apply the configuration shim only to cold imports, under the client and
    # network guards. Each replay and each malformed call gets fresh doubles.
    with (
        patch.object(dataclasses, "dataclass", _config_without_weights),
        install_rich_doubles(),
    ):
        assert "src.strategy.inference.engine" in sys.modules

    run_check = {"engine": _check_engine_replay, "malformed": _check_malformed_calls}
    for check in checks:
        run_check[check]()
        print(f"rich doubles: {check} passed")


if __name__ == "__main__":
    _child()
