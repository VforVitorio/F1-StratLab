"""Guard agent client timeouts, retries and the Layer 3 temperature warning."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_AGENTS_DIR = Path(__file__).parent.parent.parent / "src" / "agents"
_ORCHESTRATOR = _AGENTS_DIR / "strategy_orchestrator.py"
_AGENT_FILES = [
    "pace_agent.py",
    "tire_agent.py",
    "pit_strategy_agent.py",
    "race_situation_agent.py",
    "radio_agent.py",
    "rag_agent.py",
    "strategy_orchestrator.py",
]


def test_chat_openai_still_accepts_timeout_and_retries():
    """langchain-openai honors the two kwargs the agents rely on (lazy, no network)."""
    ChatOpenAI = pytest.importorskip("langchain_openai").ChatOpenAI
    client = ChatOpenAI(model="gpt-4.1-mini", api_key="test-key", timeout=120, max_retries=1)
    assert client.request_timeout == 120.0
    assert client.max_retries == 1


@pytest.mark.parametrize("filename", _AGENT_FILES)
def test_every_agent_chatopenai_has_a_timeout(filename: str):
    """Inspect API and local client constructions without loading agent weights."""
    source = (_AGENTS_DIR / filename).read_text(encoding="utf-8")
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            continue
        if call.func.id != "ChatOpenAI":
            continue
        timeouts = [kw.value for kw in call.keywords if kw.arg == "timeout"]
        assert timeouts, f"{filename}:{call.lineno} builds ChatOpenAI without a timeout"
        if isinstance(timeouts[0], ast.Constant):
            assert isinstance(timeouts[0].value, (int, float)) and timeouts[0].value > 0


def _orchestrator_cfg_defaults() -> dict[str, object]:
    """Read the configured defaults without importing the agent stack."""
    tree = ast.parse(_ORCHESTRATOR.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "OrchestratorCFG":
            fields = {}
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                    fields[stmt.target.id] = ast.literal_eval(stmt.value)
            return fields
    raise AssertionError("OrchestratorCFG not found in strategy_orchestrator.py")


def _served_orchestrator_model() -> str:
    """Resolve the same default model as the Layer 3 factory."""
    from src.agents._shared_defaults import orchestrator_model

    declared = _orchestrator_cfg_defaults()["model_name"]
    return declared or orchestrator_model()


def test_the_orchestrator_model_still_discards_temperature():
    """Detect changes to how the SDK handles the deployed model's temperature."""
    ChatOpenAI = pytest.importorskip("langchain_openai").ChatOpenAI
    model = _served_orchestrator_model()

    dropped = ChatOpenAI(model=model, api_key="test-key", temperature=0.0)
    kept = ChatOpenAI(model="gpt-4.1-mini", api_key="test-key", temperature=0.0)

    assert kept.temperature == 0.0, (
        "gpt-4.1-mini stopped honoring temperature; the sub-agents relied on it"
    )
    assert dropped.temperature is None, (
        f"{model} now KEEPS temperature - this is good news and it "
        "invalidates the audit's measurements; see this test's docstring"
    )


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_the_orchestrator_warns_when_its_temperature_is_discarded(monkeypatch, caplog):
    from types import SimpleNamespace

    import langchain_openai

    from src.agents import strategy_orchestrator as orchestrator

    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setattr(orchestrator, "_orchestrator_llm", None)
    monkeypatch.setattr(orchestrator, "_orchestrator_llm_provider", None)
    monkeypatch.setattr(orchestrator.CFG, "temperature", 0.0)

    def construct(**kwargs):
        assert kwargs["temperature"] == 0.0
        return SimpleNamespace(temperature=None, with_structured_output=lambda _schema: None)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", construct)
    built = orchestrator._get_orchestrator_llm()
    assert orchestrator._get_orchestrator_llm() is built
    messages = [
        record.message for record in caplog.records if record.name == orchestrator.logger.name
    ]
    assert len(messages) == 1
    assert "temperature=0.0 was discarded" in messages[0]
