"""Check public profile resolution and rejection of unknown profiles."""

from __future__ import annotations

import pytest

from tests.conftest import skip_no_tire_models as _skip_no_models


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
