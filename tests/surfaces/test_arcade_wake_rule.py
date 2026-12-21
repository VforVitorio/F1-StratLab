"""Effect checks for the Arcade strategy wake gate (#1201).

These tests keep the model boundary fake and drive the connector loop itself.
The scheduling contract is what matters here: context is collected on every
lap, dormant laps do not append decisions, and a manual wake can release the
currently held lap without a second connector.
"""

from __future__ import annotations

from pathlib import Path
from threading import Thread

import pandas as pd
import pytest

from src.arcade import strategy_policy, strategy_setup
from src.arcade.strategy import SimConnector, SimulateRequestDTO, StrategyState
from src.arcade.strategy_context import ReplayContext


def _connector(*, current_lap_provider=None, lap_range=None, no_llm=True) -> SimConnector:
    request = SimulateRequestDTO(
        year=2025,
        gp="Lusail",
        driver="NOR",
        team="McLaren",
        lap_range=lap_range,
        no_llm=no_llm,
        provider=None if no_llm else "lmstudio",
    )
    return SimConnector(
        request=request,
        state=StrategyState(),
        current_lap_provider=current_lap_provider,
    )


def _lap(lap: int, *, track_status: str = "") -> dict:
    return {
        "lap_number": lap,
        "driver": {
            "position": 1,
            "tyre_life": lap,
            "compound": "MEDIUM",
            "lap_time_s": 90.0,
        },
        "weather": {"track_status": track_status},
    }


def test_stop_admissibility_reuses_the_existing_rail_and_cliff_exception():
    from src.strategy.inference.guard_rails import stop_is_admissible

    assert not stop_is_admissible(4, 12, "MEDIUM", 6, False)
    assert stop_is_admissible(6, 12, "MEDIUM", 7, False)
    assert not stop_is_admissible(10, 12, "MEDIUM", 20, False)
    assert stop_is_admissible(54, 57, "MEDIUM", 20, False, cliff_p10=1)
    assert not stop_is_admissible(54, 57, "MEDIUM", 20, False, cliff_p10=99)


@pytest.mark.parametrize(("no_llm", "expected"), [(True, [6, 7, 8]), (False, list(range(4, 13)))])
def test_replay_ingests_every_lap_but_only_steps_when_eligible(monkeypatch, no_llm, expected):
    import src.simulation.replay_engine as replay_module

    ingested = []
    stepped = []

    class Runner:
        def radios_for_lap(self, lap):
            ingested.append(lap)
            return [], []

    class Engine:
        total_laps = 12

        def replay(self):
            return map(_lap, range(1, 13))

    monkeypatch.setattr(strategy_setup, "load_laps_df", lambda year: pd.DataFrame())
    monkeypatch.setattr(strategy_setup, "resolve_race_dir", lambda year, gp: Path("."))
    monkeypatch.setattr(strategy_setup, "featured_path", lambda year: Path(__file__))
    monkeypatch.setattr(strategy_setup, "_warm_models", lambda profile: None)
    monkeypatch.setattr(strategy_setup, "load_radio_corpus", lambda *_: Runner())
    monkeypatch.setattr(replay_module, "RaceReplayEngine", lambda *args, **kwargs: Engine())
    connector = _connector(lap_range=(4, 12), no_llm=no_llm)
    connector._step_once = lambda _df, lap_state, _context: stepped.append(lap_state["lap_number"])
    connector.run()

    assert ingested == list(range(1, 13))
    assert stepped == expected
    assert connector._state.finished
    if not no_llm:
        assert connector._state.wake_state == "awake · rich profile ungated"


def test_replay_keeps_one_lap_of_display_lag():
    assert not strategy_policy.is_stale(5, None)
    assert not strategy_policy.is_stale(5, 6)
    assert strategy_policy.is_stale(5, 7)


@pytest.mark.parametrize("field", ["position", "tyre_life", "lap_time_s"])
def test_incomplete_measurements_skip_inference(field):
    driver = _lap(4)["driver"]
    assert strategy_policy.lap_skip_reason(driver) is None
    assert strategy_policy.lap_skip_reason({}) == "DNF"
    driver[field] = None
    assert "incomplete lap" in strategy_policy.lap_skip_reason(driver)


def test_track_status_wakes_when_the_radio_corpus_has_no_deploy_event():
    assert (
        strategy_policy.wake_reason(
            _lap(2, track_status="4"), 12, sc_active=False, manual_override=False
        )
        == "track neutralisation"
    )


def test_safety_car_persists_across_a_bad_radio_row_until_release():
    class Runner:
        def radios_for_lap(self, lap):
            if lap == 2:
                raise ValueError("malformed radio")
            event = "SAFETY_CAR_DEPLOYED" if lap == 1 else "SAFETY_CAR_ENDING"
            return [], [{"event_type": event}]

    context = ReplayContext(Runner())
    assert len(context.collect(1)[1]) == 1
    radios, events = context.collect(2)
    assert not radios and len(events) == 1 and context.sc_active
    assert (
        strategy_policy.wake_reason(_lap(2), 12, sc_active=context.sc_active, manual_override=False)
        == "Safety Car/VSC tracker"
    )
    context.collect(3)
    assert not context.sc_active
    assert ReplayContext(None).collect(2) == ([], [])


def test_manual_wake_releases_a_current_dormant_lap():
    connector = _connector(current_lap_provider=lambda: 5)
    result: list[bool] = []
    worker = Thread(
        target=lambda: result.append(connector._wait_for_dormant_progress(5, poll_interval_s=0.01))
    )
    worker.start()
    connector.toggle_manual_override()
    worker.join(timeout=1.0)

    assert not worker.is_alive()
    assert result == [True]


def test_dormant_status_identifies_the_held_decision_lap():
    from src.pitwall.agents_view.panels import build_status_bar

    payload = {
        "arcade": {"lap": 9},
        "strategy": {
            "wake_state": "dormant · no admissible stop",
            "latest": {"lap_number": 8},
        },
    }

    assert build_status_bar(payload) == {
        "text": "lap 9 · dormant · no admissible stop · last decision L8",
        "transient": False,
    }
