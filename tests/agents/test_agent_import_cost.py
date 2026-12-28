"""Keep provider and NLP imports lazy while preserving the availability and first-use paths."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Packages no agent import may pull in. Each is a lazy path that regressed once.
FORBIDDEN = ("langchain_openai", "transformers", "sentence_transformers", "qdrant_client")

# The flag each module publishes to say the LLM path is available. A find_spec
# typo would set every one of these to False, and the only symptom would be
# "langchain_openai is not installed" raised on the first real LLM call.
AVAILABILITY_FLAGS = {
    "src.agents.strategy_orchestrator": "_LC_OK",
    "src.agents.radio_agent": "_LC_OK",
    "src.agents.rag_agent": "_LC_OK",
    "src.agents.tire_agent": "_LANGGRAPH_AVAILABLE",
    "src.agents.race_situation_agent": "_LANGGRAPH_AVAILABLE",
    "src.agents.pit_strategy_agent": "_LANGGRAPH_AVAILABLE",
}

_PROBE = """
import json, sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, {root!r})
import src.agents.strategy_orchestrator  # pulls all six agents and the retriever
from src.agents import radio_agent

flags = {{}}
for name, attr in {flags!r}.items():
    flags[name] = getattr(sys.modules[name], attr)

print("@@" + json.dumps({{
    "loaded": sorted(m for m in sys.modules if "." not in m),
    "flags": flags,
    "radio_pipeline_built": radio_agent.CFG._pipeline is not None,
    "radio_dead_globals": [g for g in ("LAPS", "RCM_DF") if hasattr(radio_agent, g)],
}}))
"""


@pytest.fixture(scope="module")
def fresh_import() -> dict:
    """Probe the real import graph in a fresh interpreter."""
    configured_root = os.getenv("F1_STRAT_DATA_ROOT")
    data_root = Path(configured_root).expanduser() if configured_root else ROOT / "data"
    routing_config = data_root / "models" / "tire_degradation" / "routing_config.json"
    if not routing_config.is_file():
        reason = f"model artifacts are not installed; missing {routing_config}"
        if os.getenv("F1_REQUIRE_DATA_TIER") == "1":
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)

    source = _PROBE.format(root=str(ROOT), flags=AVAILABILITY_FLAGS)
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        f"agent import exited with {result.returncode}: {result.stderr[-400:]}"
    )
    marker = [ln for ln in result.stdout.splitlines() if ln.startswith("@@")]
    assert marker, f"agent import did not produce its result marker: {result.stderr[-400:]}"
    result_payload = json.loads(marker[-1][2:])
    assert set(result_payload) == {
        "loaded",
        "flags",
        "radio_pipeline_built",
        "radio_dead_globals",
    }
    assert isinstance(result_payload["loaded"], list)
    assert set(result_payload["loaded"]) >= {"src", "sys"}
    assert isinstance(result_payload["flags"], dict)
    assert isinstance(result_payload["radio_pipeline_built"], bool)
    assert isinstance(result_payload["radio_dead_globals"], list)
    return result_payload


@pytest.mark.data
@pytest.mark.parametrize("package", FORBIDDEN)
def test_the_import_does_not_pull_the_llm_stack(fresh_import: dict, package: str) -> None:
    """One case per package, so a failure names which deferral came undone."""
    assert package not in fresh_import["loaded"]


@pytest.mark.data
def test_the_radio_models_are_not_built_at_import(fresh_import: dict) -> None:
    """Three transformer checkpoints, 17 s measured, on a run that may never
    analyse a radio message. `RadioAgentCFG.pipeline` builds them on first read.
    """
    assert fresh_import["radio_pipeline_built"] is False


@pytest.mark.data
def test_the_dead_frame_globals_are_gone(fresh_import: dict) -> None:
    """`LAPS` was a full copy of the race frame, taken per lap and read by
    nothing; `RCM_DF` was never even written. The module docstring said so.
    """
    assert fresh_import["radio_dead_globals"] == []


@pytest.mark.data
@pytest.mark.parametrize("module", sorted(AVAILABILITY_FLAGS))
def test_the_llm_path_still_reports_itself_available(fresh_import: dict, module: str) -> None:
    """Detect a misspelled availability probe that would disable construction."""
    assert fresh_import["flags"][module] is True


def test_the_radio_pipeline_builds_when_it_is_asked_for() -> None:
    from src.agents.radio_agent import RadioAgentCFG

    calls: list[str] = []
    cfg = RadioAgentCFG.__new__(RadioAgentCFG)
    cfg.device = "cpu"

    def fake_loader(name, result):
        def load(*_):
            calls.append(name)
            return result

        return load

    cfg._load_sentiment_model = fake_loader("sentiment", ("tok", "model"))
    cfg._load_intent_model = fake_loader("intent", ("model", ()))
    cfg._load_ner_model = fake_loader("ner", ("tok", "model", {}, {}))
    cfg.__post_init__()
    assert calls == []

    pipeline = cfg.pipeline
    assert sorted(pipeline) == [
        "intent_model",
        "ner_id2label",
        "ner_label2id",
        "ner_model",
        "ner_tokenizer",
        "sentiment_model",
        "sentiment_tokenizer",
    ]
    assert sorted(calls) == ["intent", "ner", "sentiment"]

    assert cfg.pipeline is pipeline
    assert sorted(calls) == ["intent", "ner", "sentiment"], "the second read reloaded"
