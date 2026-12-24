"""Verify the always-on scheduler without external models or providers."""

import sys
from contextvars import ContextVar
from threading import Barrier, Event
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from src.agents.radio_agent import CFG, RadioMessage, run_rcm_pipeline
from src.f1_strat_manager.rcm_events import RCMEvent
from src.strategy.inference.parallel import AlwaysOnStageError, run_always_on


@pytest.fixture
def stages(monkeypatch):
    """Replace work at the four stage boundaries while keeping real scheduling."""
    from src.agents import pace_agent

    def install(*, pace, tire, situation, radio):
        models = ModuleType("src.strategy.inference.direct_models")
        models.run_tire = tire
        models.run_situation = situation
        conditional = ModuleType("src.strategy.inference.direct_conditional")
        conditional.run_radio = radio
        monkeypatch.setattr(pace_agent, "run_pace_agent_from_state", pace)
        monkeypatch.setitem(sys.modules, models.__name__, models)
        monkeypatch.setitem(sys.modules, conditional.__name__, conditional)

    monkeypatch.delenv("F1_STRAT_PARALLEL_AGENTS", raising=False)
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    return install


@pytest.fixture
def inputs():
    return (
        SimpleNamespace(
            lap=12,
            radio_msgs=[],
            rcm_events=[
                {
                    "message": "SAFETY CAR DEPLOYED",
                    "category": "SafetyCar",
                    "lap": "12",
                    "flag": None,
                    "RacingNumber": "4",
                },
                RCMEvent(message="GREEN LIGHT", flag="GREEN", category="Flag", lap=11),
            ],
        ),
        pd.DataFrame({"LapNumber": [11, 12]}),
        {"lap_number": 12},
    )


@pytest.mark.parametrize(
    ("profile", "warm_radio", "provider"),
    [
        ("fast", False, "openai"),
        ("rich", False, "openai"),
        ("rich", False, "chatgpt"),
        ("fast", True, "openai"),
    ],
)
def test_parallel_stages_overlap_and_preserve_results(
    stages, inputs, monkeypatch, profile, warm_radio, provider
):
    monkeypatch.setenv("F1_STRAT_PARALLEL_AGENTS", "1")
    if profile == "rich":
        monkeypatch.setenv("F1_LLM_PROVIDER", provider)

    race, laps, lap_state = inputs
    expected_messages = []
    if warm_radio:
        monkeypatch.setattr(CFG, "_pipeline", {})
        message = RadioMessage(driver="NOR", lap=12, text="Box this lap")
        race.radio_msgs = [message]
        expected_messages = [message]

    overlap = Barrier(4)
    request = ContextVar("request")

    def pace(state):
        assert state is lap_state
        assert request.get() == "lap-12"
        overlap.wait(timeout=5)
        return "pace"

    def tire(state, frame, *, profile):
        assert state is lap_state
        assert frame is laps
        assert request.get() == "lap-12"
        overlap.wait(timeout=5)
        return {"tire": profile}

    def situation(state, frame, *, profile):
        assert frame is laps
        assert request.get() == "lap-12"
        overlap.wait(timeout=5)
        assert state["rcm_events"][1] is race.rcm_events[1]
        return [run_rcm_pipeline(event)["event_type"] for event in state["rcm_events"]]

    def radio(state, frame, *, profile):
        assert frame is laps
        assert request.get() == "lap-12"
        overlap.wait(timeout=5)
        assert state["lap"] == 12
        assert state["radio_msgs"] == expected_messages
        parsed = run_rcm_pipeline(state["rcm_events"][0])
        return parsed["car_number"], parsed["flag"], parsed["is_alert"]

    stages(pace=pace, tire=tire, situation=situation, radio=radio)
    token = request.set("lap-12")
    try:
        parallel = run_always_on(*inputs, profile=profile)
        monkeypatch.delenv("F1_STRAT_PARALLEL_AGENTS")
        # A single-party barrier leaves the stage logic unchanged in pairwise mode.
        overlap = Barrier(1)
        pairwise = run_always_on(*inputs, profile=profile)
    finally:
        request.reset(token)

    assert parallel == pairwise
    assert parallel[0:2] == ("pace", {"tire": profile})
    assert parallel[2][0] == "SAFETY_CAR_DEPLOYED"
    assert parallel[3] == ("4", "", True)
    assert lap_state == {"lap_number": 12}


@pytest.mark.parametrize(
    ("profile", "environ", "cold_radio"),
    [
        ("fast", {}, False),
        ("rich", {"F1_STRAT_PARALLEL_AGENTS": "1"}, False),
        ("rich", {"F1_STRAT_PARALLEL_AGENTS": "1", "F1_LLM_PROVIDER": "lmstudio"}, False),
        (
            "rich",
            {
                "F1_STRAT_PARALLEL_AGENTS": "1",
                "F1_LLM_PROVIDER": "openai",
                "OPENAI_BASE_URL": "http://localhost:1234/v1",
            },
            False,
        ),
        ("fast", {"F1_STRAT_PARALLEL_AGENTS": "1"}, True),
    ],
)
def test_fallback_keeps_pace_situation_pair_and_runs_torch_stages_in_order(
    stages, inputs, monkeypatch, profile, environ, cold_radio
):
    for key, value in environ.items():
        monkeypatch.setenv(key, value)
    if cold_radio:
        monkeypatch.setattr(CFG, "_pipeline", None)
        inputs[0].radio_msgs = [{"driver": "NOR", "text": "Box this lap"}]

    pair = Barrier(2)
    pace_done, situation_done, tire_done = Event(), Event(), Event()

    def pace(state):
        pair.wait(timeout=5)
        pace_done.set()
        return 1

    def situation(state, frame, *, profile):
        pair.wait(timeout=5)
        situation_done.set()
        return 3

    def tire(state, frame, *, profile):
        assert pace_done.is_set() and situation_done.is_set()
        tire_done.set()
        return 2

    def radio(state, frame, *, profile):
        assert tire_done.is_set()
        if cold_radio:
            assert state["radio_msgs"] == [RadioMessage(driver="NOR", lap=0, text="Box this lap")]
        return 4

    stages(pace=pace, tire=tire, situation=situation, radio=radio)
    assert run_always_on(*inputs, profile=profile) == (1, 2, 3, 4)


def test_failure_names_the_stage_and_does_not_repeat_work(stages, inputs, monkeypatch):
    monkeypatch.setenv("F1_STRAT_PARALLEL_AGENTS", "1")
    overlap = Barrier(4)
    calls = []
    cause = ValueError("invalid tire features")

    def finish(stage):
        calls.append(stage)
        overlap.wait(timeout=5)
        return stage

    def tire(state, frame, *, profile):
        finish("tire")
        raise cause

    stages(
        pace=lambda state: finish("pace"),
        tire=tire,
        situation=lambda state, frame, *, profile: finish("situation"),
        radio=lambda state, frame, *, profile: finish("radio"),
    )
    with pytest.raises(AlwaysOnStageError, match="tire") as caught:
        run_always_on(*inputs, profile="fast")

    assert caught.value.stage == "tire"
    assert caught.value.__cause__ is cause
    assert sorted(calls) == ["pace", "radio", "situation", "tire"]
