"""Contract tests for the shared inference engine's public dispatch.

Covers the three supported simulation profiles and the unknown-profile guard.

Data-tier: importing the engine pulls ``src.agents.strategy_orchestrator``, whose
sub-agent modules read model configs at import time, so this carries the same
``_skip_no_models`` guard as the other agent-touching tests. The full
engine-vs-orchestrator byte-parity test (the anti-drift guard) lands with the
no-llm profile in Phase 1.2 (it additionally needs the FakeOpenAI stub on :1234).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import skip_no_tire_models as _skip_no_models

ROOT = Path(__file__).parent.parent.parent


@_skip_no_models
def test_supported_profiles():
    from src.strategy.inference.engine import PROFILES

    assert PROFILES == ("rich", "fast", "no-llm")


def test_profile_setting_cannot_enable_a_provider_offline(monkeypatch):
    from src.f1_strat_manager.profiles import replay_profile

    monkeypatch.setenv("F1_STRAT_PROFILE", "fast")
    assert replay_profile(no_llm=False) == "fast"
    assert replay_profile(no_llm=False, requested="rich") == "rich"
    assert replay_profile(no_llm=True) == "no-llm"
    monkeypatch.setenv("F1_STRAT_PROFILE", "unknown")
    with pytest.raises(ValueError, match="F1_STRAT_PROFILE"):
        replay_profile(no_llm=False)


@_skip_no_models
def test_unknown_profile_raises():
    from src.strategy.inference.engine import run_lap

    with pytest.raises(ValueError):
        run_lap(None, None, profile="does-not-exist")
