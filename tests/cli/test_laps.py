"""Verify CLI lap selection, inference order and per-run decision memory."""

import sys
from collections import UserDict
from types import SimpleNamespace

import pandas as pd
import pytest

from scripts.cli import laps
from scripts.cli.race_data import RaceData


def _lap(number, *, rivals=None, **driver_fields):
    driver = {"position": 3, "tyre_life": 5, "lap_time_s": "88.234", "compound": "MEDIUM"}
    driver.update(driver_fields)
    return {"lap_number": number, "driver": driver, "rivals": rivals or []}


@pytest.mark.parametrize(("profile", "rival"), [("rich", "ver"), ("no-llm", None)])
def test_laps_preserve_guards_radio_and_prior_history(monkeypatch, profile, rival):
    ahead = {"driver": "LEC", "position": 2, "interval_to_driver_s": "-1.25"}
    tracked = {"driver": "VeR", "position": 5, "interval_to_driver_s": 3.2}
    states = [
        _lap(1),
        {"lap_number": 2},
        _lap(3, position=None),
        _lap(4, tyre_life=None),
        _lap(5, lap_time_s=None),
        _lap(6, rivals=[ahead, tracked]),
        _lap(7),
        _lap(8, rivals=[ahead, tracked]),
        _lap(9),
        _lap(10),
        _lap(11),
    ]
    events = []
    replayed = []
    histories = {}
    seen_memories = []
    featured = pd.DataFrame()
    outputs = {"pit_out": object()}

    def replay():
        for state in states:
            replayed.append(state["lap_number"])
            yield state

    def build(state, *, driver):
        assert state is states[state["lap_number"] - 1]
        assert driver == "NOR"
        events.append(("build", state["lap_number"]))
        return []

    def apply_radio(state, *, lap_num, compound, tyre_life, position, gap_ahead):
        events.append(("radio", lap_num))
        assert (compound, tyre_life, position) == ("MEDIUM", 5, 3)
        assert gap_ahead == (1.25 if lap_num in (6, 8) else 0.0)
        state.append(lap_num)

    def infer(state, frame, lap_state, **kwargs):
        number = lap_state["lap_number"]
        events.append(("infer", number))
        assert state == [number]
        assert frame is featured
        assert lap_state is states[number - 1]
        assert kwargs["profile"] == profile
        memory = kwargs["memory"]
        seen_memories.append(memory)
        histories[number] = memory.block()
        if number == 7:
            raise RuntimeError("local inference failed")
        recommendation = SimpleNamespace(action="STAY_OUT" if number == 6 else "PIT_NOW")
        return recommendation, outputs, {}

    class RecordingMemory(laps.DecisionMemory):
        def record(self, lap, recommendation):
            events.append(("record", lap))
            super().record(lap, recommendation)

    monkeypatch.setattr(laps, "build_race_state", build)
    monkeypatch.setattr(laps, "DecisionMemory", RecordingMemory)
    monkeypatch.setitem(
        sys.modules, "src.strategy.inference.engine", SimpleNamespace(run_lap=infer)
    )
    race = RaceData(featured, SimpleNamespace(replay=replay), 2, 9, {})
    radio = SimpleNamespace(apply_to_lap=apply_radio)

    outcomes = list(
        laps.iter_lap_outcomes(
            race,
            radio,
            driver="NOR",
            profile=profile,
            rival=rival,
            on_start=lambda number: events.append(("start", number)),
            on_inference_start=lambda number: events.append(("inference_start", number)),
        )
    )

    assert replayed == list(range(1, 11))
    assert [(row.lap_num, row.status) for row in outcomes] == [
        (2, "DNF"),
        (3, "INCOMPLETE"),
        (4, "INCOMPLETE"),
        (5, "INCOMPLETE"),
        (6, "OK"),
        (7, "ERROR"),
        (8, "OK"),
        (9, "OK"),
    ]
    assert all(row.elapsed_s is None and row.telemetry is None for row in outcomes[:4])
    assert events == [
        (stage, number)
        for number in (6, 7, 8, 9)
        for stage in ("start", "build", "radio", "inference_start", "infer", "record")
        if number != 7 or stage != "record"
    ]
    assert all(memory is seen_memories[0] for memory in seen_memories)
    first, failed, changed, repeated = outcomes[4:]
    assert first.prior_history is None and not first.call_changed
    assert first.telemetry.rival == (tracked if rival else None)
    assert first.telemetry.lap_time_s == 88.234
    assert first.agent_outputs is outputs
    assert isinstance(failed.error, RuntimeError)
    assert str(failed.error) == "local inference failed"
    assert failed.elapsed_s >= 0
    assert failed.agent_outputs is None and failed.recommendation is None
    assert changed.prior_history == histories[7] == histories[8]
    assert "STAY_OUT" in changed.prior_history
    assert changed.call_changed and changed.recommendation.action == "PIT_NOW"
    assert "PIT_NOW" in repeated.prior_history
    assert not repeated.call_changed
    assert repeated.telemetry.rival is None

    new_run_first_success = next(
        row
        for row in laps.iter_lap_outcomes(race, radio, driver="NOR", profile=profile)
        if row.status == "OK"
    )
    assert seen_memories[-1] is not seen_memories[0]
    assert new_run_first_success.prior_history is None


def test_keyboard_interrupt_reaches_the_run_boundary(monkeypatch):
    state = _lap(5)
    race = RaceData(pd.DataFrame(), SimpleNamespace(replay=lambda: iter([state])), 5, 5, {})
    radio = SimpleNamespace(apply_to_lap=lambda *args, **kwargs: None)

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(laps, "build_race_state", lambda *args, **kwargs: object())
    monkeypatch.setitem(
        sys.modules, "src.strategy.inference.engine", SimpleNamespace(run_lap=interrupt)
    )
    with pytest.raises(KeyboardInterrupt):
        next(laps.iter_lap_outcomes(race, radio, driver="NOR", profile="no-llm"))


def test_input_fingerprint_captures_slots_without_using_object_identity():
    class Session:
        __slots__ = ("driver",)

    class State(Session):
        __slots__ = ("rcm_events", "unset")

        def __init__(self, deployed):
            self.driver = "NOR"
            self.rcm_events = [{"deployed": deployed}]

    fingerprint = laps._lap_input_fingerprint
    deployed = fingerprint(State(True), {}, None)
    assert deployed == fingerprint(State(True), {}, None)
    assert deployed != fingerprint(State(False), {}, None)
    other_driver = State(True)
    other_driver.driver = "VER"
    assert deployed != fingerprint(other_driver, {}, None)


def test_input_fingerprint_keeps_mixed_mapping_keys_and_ignores_insertion_order():
    fingerprint = laps._lap_input_fingerprint
    original = {"sector": UserDict([(1, "clear"), ("1", "yellow"), ((1, 2), "SC")])}
    reordered = {"sector": UserDict([((1, 2), "SC"), ("1", "yellow"), (1, "clear")])}
    swapped = {"sector": UserDict([(1, "yellow"), ("1", "clear"), ((1, 2), "SC")])}
    assert fingerprint({}, original, None) == fingerprint({}, reordered, None)
    assert fingerprint({}, original, None) != fingerprint({}, swapped, None)
    assert fingerprint({}, {1: "SC"}, None) != fingerprint({}, {"1": "SC"}, None)
