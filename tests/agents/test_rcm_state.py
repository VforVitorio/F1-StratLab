"""Track SC and VSC across quiet laps and through the agent adapter."""

from __future__ import annotations

import pytest

from src.nlp.rcm_state import _MAX_SC_LAPS, RaceControlStateTracker

# Pre-classified RCM event dicts (the cheap path: RaceStateManager/agents already
# accept `event_type` dicts, so the tracker uses them verbatim without parsing).
DEPLOY = {"event_type": "SAFETY_CAR_DEPLOYED"}
ENDING = {"event_type": "SAFETY_CAR_ENDING"}
VSC_DEPLOY = {"event_type": "VIRTUAL_SAFETY_CAR_DEPLOYED"}
VSC_END = {"event_type": "VIRTUAL_SAFETY_CAR_ENDING"}


def test_sc_persists_between_deploy_and_release():
    """The core NR-02 fix: SC stays active on the laps with no fresh message."""
    t = RaceControlStateTracker()

    t.ingest(7, [DEPLOY])
    assert t.sc_active and t.deployed_lap == 7
    assert not t.should_inject(7)  # deploy lap already carries the real message

    t.ingest(8, [])  # no fresh message -> must persist
    assert t.sc_active and t.should_inject(8)
    t.ingest(9, [])
    assert t.sc_active and t.should_inject(9)

    t.ingest(10, [ENDING])
    assert not t.sc_active
    assert not t.should_inject(10)

    t.ingest(11, [])  # stays clear afterwards
    assert not t.sc_active


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_synthetic_event_survives_engine_coercion_and_fires_override():
    from src.agents.race_situation_agent import _sc_active_from_rcm
    from src.agents.strategy_orchestrator import _to_rcm_event

    tracker = RaceControlStateTracker()
    tracker.ingest(7, [DEPLOY])
    tracker.ingest(8, [])
    assert tracker.should_inject(8)
    event = tracker.synthetic_event()
    assert event["message"] == "SAFETY CAR DEPLOYED"
    assert event["category"] == "SafetyCar"
    assert _sc_active_from_rcm([_to_rcm_event(event)]) is True


def test_vsc_tracked_separately():
    t = RaceControlStateTracker()
    t.ingest(3, [VSC_DEPLOY])
    assert t.sc_active and t.sc_kind == "VSC"
    assert t.synthetic_event()["message"] == "VIRTUAL SAFETY CAR DEPLOYED"
    t.ingest(4, [VSC_END])
    assert not t.sc_active


def test_release_wins_over_deploy_in_same_window():
    """A deploy + ending in one lap's events releases (matches the classifier)."""
    t = RaceControlStateTracker()
    t.ingest(5, [DEPLOY, ENDING])
    assert not t.sc_active


def test_safety_valve_clears_a_missed_release():
    """A deploy with no release must not pin SC for the whole race."""
    t = RaceControlStateTracker()
    t.ingest(5, [DEPLOY])
    for lap in range(6, 5 + _MAX_SC_LAPS):
        t.ingest(lap, [])
        assert t.sc_active  # still within the generous cap
    t.ingest(5 + _MAX_SC_LAPS, [])
    assert not t.sc_active  # cap reached -> auto-cleared


def test_safety_car_in_this_lap_classifies_as_ending():
    from src.agents.radio_agent import RCMEvent, _classify_rcm_event

    end = RCMEvent(
        message="SAFETY CAR IN THIS LAP",
        flag="",
        category="SafetyCar",
        lap=10,
        racing_number=None,
        scope="",
    )
    assert _classify_rcm_event(end) == "SAFETY_CAR_ENDING"
    dep = RCMEvent(
        message="SAFETY CAR DEPLOYED",
        flag="",
        category="SafetyCar",
        lap=7,
        racing_number=None,
        scope="",
    )
    assert _classify_rcm_event(dep) == "SAFETY_CAR_DEPLOYED"
