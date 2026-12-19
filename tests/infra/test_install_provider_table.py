"""Document the no-provider case and exercise resolution without a live backend."""

import re
from pathlib import Path

import pytest
from dotenv import dotenv_values

from src.f1_strat_manager.provider import ProviderError, resolve_provider

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("configured", [None, "", " ", "unknown"])
def test_missing_or_invalid_provider_never_selects_a_service(monkeypatch, configured):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    if configured is None:
        monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("F1_LLM_PROVIDER", configured)
    with pytest.raises(ProviderError, match="F1_LLM_PROVIDER"):
        resolve_provider()
    assert resolve_provider("openai", no_llm=True) is None


@pytest.mark.parametrize("chosen,other", [("openai", "lmstudio"), ("lmstudio", "openai")])
def test_override_is_temporary(monkeypatch, chosen, other):
    monkeypatch.setenv("F1_LLM_PROVIDER", other)
    assert resolve_provider(chosen) == chosen
    assert resolve_provider() == other
    with pytest.raises(ProviderError):
        resolve_provider("unknown")


def test_example_env_does_not_opt_in():
    assert not dotenv_values(ROOT / ".env.example").get("F1_LLM_PROVIDER")


def test_judge_requires_selection_before_loading_radios(monkeypatch):
    from src.strategy.eval.alert_llm import build_alert_llm_report

    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    with pytest.raises(ProviderError, match="F1_LLM_PROVIDER"):
        build_alert_llm_report()


def test_install_table_has_no_implicit_provider():
    guide = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    for surface in (
        "`f1-sim`",
        "`f1-arcade`, `f1-pitwall`",
        "`f1-webapp` chat tab",
        "backend `POST /simulate`",
    ):
        row = re.search(rf"^\|\s*{re.escape(surface)}\s*\|[^|]*\|([^|]*)\|", guide, re.M)
        assert row and row[1].strip().startswith("No default"), surface


def test_webapp_chat_uses_the_central_provider_configuration() -> None:
    source = ROOT / "src/telemetry/backend/services/chatbot/llm_service.py"
    if not source.exists():
        pytest.skip("telemetry submodule not initialised")
    assert "configured_chat_provider()" in source.read_text(encoding="utf-8")
