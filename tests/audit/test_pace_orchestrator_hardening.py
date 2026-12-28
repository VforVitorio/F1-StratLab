"""Ground N31's reported stint end against its pit, cliff and race limits."""

import pytest


@pytest.mark.usefixtures("plan_agent_artifacts")
@pytest.mark.parametrize(
    ("reported", "target", "compound", "cliff", "expected"),
    [
        pytest.param(57, 7, "HARD", 20.0, 27, id="outside-anchor-band"),
        pytest.param(29, 7, "HARD", 20.0, 29, id="plausible-report"),
        pytest.param(95, 50, "HARD", 38.0, 57, id="race-distance-cap"),
        pytest.param(57, None, None, None, 57, id="no-anchor"),
    ],
)
def test_expected_stint_end_uses_available_race_evidence(
    reported, target, compound, cliff, expected
):
    from src.agents.strategy_orchestrator import _clamp_expected_stint_end

    assert _clamp_expected_stint_end(reported, target, compound, cliff, 57) == expected
