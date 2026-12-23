"""Verify fast cadence without loading models or constructing a provider."""

from types import SimpleNamespace

import pytest

from src.nlp.rcm_state import RaceControlStateTracker
from src.strategy.inference import fast
from src.strategy.inference.decision_memory import DecisionMemory


def _signals(
    lap,
    *,
    driver="NOR",
    year=2025,
    gp="Lusail",
    session_key=None,
    active=(),
    best_mc="STAY_OUT",
    warning="OK",
    sc=False,
    vsc=False,
    alerts=(),
):
    return {
        "race_state": SimpleNamespace(driver=driver, lap=lap),
        "lap_state": {"session_meta": {"year": year, "gp_name": gp, "session_key": session_key}},
        "active": set(active),
        "best_mc": best_mc,
        "tire_out": SimpleNamespace(warning_level=warning),
        "situation_out": SimpleNamespace(sc_currently_active=sc, vsc_active=vsc),
        "radio_out": SimpleNamespace(alerts=list(alerts)),
    }


@pytest.mark.parametrize(("configured", "expected"), [(None, [1, 5, 9]), ("2", [1, 3, 5, 7, 9])])
def test_quiet_laps_keep_continuity_until_synthesis_is_due(monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv("F1_STRAT_FAST_INTERVAL", raising=False)
    else:
        monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", configured)

    memory = DecisionMemory()
    synthesized_laps = []
    for lap in range(1, 10):
        signals = _signals(lap)
        synthesized = fast.should_synthesize(memory, **signals)
        if synthesized:
            synthesized_laps.append(lap)
        fast.record_synthesis(memory, **signals, synthesized=synthesized)

    assert synthesized_laps == expected


@pytest.mark.parametrize("configured", ["0", "-1", "3.5", ""])
def test_invalid_interval_is_rejected(monkeypatch, configured):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", configured)
    with pytest.raises(ValueError, match="F1_STRAT_FAST_INTERVAL"):
        fast.should_synthesize(DecisionMemory(), **_signals(1))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({}, {"active": {"N28", "N30"}}),
        ({"active": {"N28", "N30"}}, {}),
        ({"active": {"N28"}}, {"active": {"N28"}, "best_mc": "PIT_NOW"}),
        ({}, {"warning": "MONITOR"}),
        ({"warning": "PIT_SOON"}, {"warning": "MONITOR"}),
        ({}, {"sc": True}),
        ({"sc": True}, {"sc": True, "vsc": True}),
        ({"sc": True, "vsc": True}, {}),
    ],
)
def test_categorical_changes_trigger_synthesis(monkeypatch, before, after):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "60")
    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(1, **before))

    assert fast.should_synthesize(memory, **_signals(2, **after))

    fast.record_synthesis(memory, **_signals(2, **after))
    assert not fast.should_synthesize(memory, **_signals(3, **after))


@pytest.mark.parametrize("action", ["PIT_NOW", "UNDERCUT", "OVERCUT"])
def test_missing_pit_plan_requires_a_fresh_synthesis(action):
    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(10, best_mc=action))
    assert fast.should_synthesize(memory, **_signals(11, best_mc=action))


def test_repeated_radio_text_distinguishes_new_clips_from_replay():
    from src.agents.radio_agent import RadioMessage, _build_alerts

    def warning(lap, timestamp):
        clip = RadioMessage(driver="NOR", text="Front lockup", lap=lap, timestamp=timestamp)
        analysis = {"intent": "WARNING", "sentiment": "negative", "entities": []}
        return _build_alerts([{"message": clip.text, "analysis": analysis}], [], [clip])

    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(10, alerts=warning(10, "12:02:30")))
    assert not fast.should_synthesize(memory, **_signals(11, alerts=warning(10, "12:02:30")))
    assert fast.should_synthesize(memory, **_signals(11, alerts=warning(10, "12:02:32")))
    assert fast.should_synthesize(memory, **_signals(11, alerts=warning(11, "12:02:30")))


@pytest.mark.parametrize("kind", ["SAFETY CAR", "VIRTUAL SAFETY CAR"])
def test_tracker_reassertions_keep_the_interval_until_a_new_event(monkeypatch, kind):
    from src.agents.radio_agent import run_radio_agent

    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "4")
    tracker = RaceControlStateTracker()
    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(11))
    synthesized_laps = []
    messages = {12: f"{kind} DEPLOYED", 17: f"{kind} ENDING", 18: f"{kind} DEPLOYED"}
    for lap in range(12, 20):
        events = []
        if lap in messages:
            events.append({"category": "SafetyCar", "message": messages[lap], "lap": lap})
        tracker.ingest(lap, events)
        if tracker.should_inject(lap):
            events.append(tracker.synthetic_event())
        radio = run_radio_agent({"lap": lap, "rcm_events": events}, synthesize=False)
        if 12 <= lap <= 16:
            assert radio.alerts[0]["lap"] == lap
            assert radio.alerts[0]["message"] == f"{kind} DEPLOYED"
        if lap == 19:
            radio.alerts.append(
                {"source": "radio", "driver": "NOR", "intent": "WARNING", "message": "Lockup"}
            )
        signals = _signals(
            lap, sc=tracker.sc_active, vsc=tracker.sc_kind == "VSC", alerts=radio.alerts
        )
        synthesized = fast.should_synthesize(memory, **signals)
        if synthesized:
            synthesized_laps.append(lap)
        fast.record_synthesis(memory, **signals, synthesized=synthesized)

    assert synthesized_laps == [12, 16, 17, 18, 19]


def test_new_alerts_trigger_without_repeating_alerts_from_the_previous_window(monkeypatch):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "60")
    memory = DecisionMemory()
    instruction = {"source": "rcm", "event_type": "YELLOW_FLAG", "message": "TURN 1", "lap": 1}
    warning = {"source": "radio", "driver": "NOR", "intent": "WARNING", "message": "Front lockup"}
    fast.record_synthesis(memory, **_signals(1, alerts=[instruction]))

    assert fast.should_synthesize(memory, **_signals(2, alerts=[instruction, warning]))
    fast.record_synthesis(memory, **_signals(2, alerts=[instruction, warning]))
    assert not fast.should_synthesize(memory, **_signals(3, alerts=[warning, instruction]))
    assert not fast.should_synthesize(memory, **_signals(3, alerts=[warning]))
    fast.record_synthesis(memory, **_signals(3, alerts=[warning]), synthesized=False)

    new_instruction = {**instruction, "lap": 4}
    assert fast.should_synthesize(memory, **_signals(4, alerts=[warning, new_instruction]))


@pytest.mark.parametrize(
    ("next_lap", "changes"),
    [
        (12, {}),
        (10, {}),
        (1, {}),
        (11, {"driver": "PIA"}),
        (11, {"year": 2026}),
        (11, {"gp": "Austin"}),
        (11, {"session_key": 123}),
    ],
)
def test_discontinuity_starts_a_new_cadence(monkeypatch, next_lap, changes):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "60")
    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(10))

    assert fast.should_synthesize(memory, **_signals(next_lap, **changes))
    fast.record_synthesis(memory, **_signals(next_lap, **changes))
    assert not fast.should_synthesize(memory, **_signals(next_lap + 1, **changes))


def test_unrecorded_synthesis_can_be_retried_and_preserves_interval(monkeypatch):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "4")
    memory = DecisionMemory()
    fast.record_synthesis(memory, **_signals(1))
    event = _signals(2, warning="MONITOR")
    assert fast.should_synthesize(memory, **event)
    assert fast.should_synthesize(memory, **event)
    assert not fast.should_synthesize(memory, **_signals(2))

    fast.record_synthesis(memory, **event)
    for lap in (3, 4, 5):
        quiet = _signals(lap, warning="MONITOR")
        assert not fast.should_synthesize(memory, **quiet)
        fast.record_synthesis(memory, **quiet, synthesized=False)
    assert fast.should_synthesize(memory, **_signals(6, warning="MONITOR"))


def test_memory_is_local_and_profile_switch_resets_cadence(monkeypatch):
    monkeypatch.setenv("F1_STRAT_FAST_INTERVAL", "60")
    memory = DecisionMemory()
    first = _signals(1)
    second = _signals(2)
    fast.record_synthesis(memory, **first)

    assert not fast.should_synthesize(memory, **second)
    assert fast.should_synthesize(DecisionMemory(), **second)
    fast.record_synthesis(None, **first)
    fast.reset_cadence(None)
    assert fast.should_synthesize(None, **second)

    fast.reset_cadence(memory)
    assert fast.should_synthesize(memory, **second)
