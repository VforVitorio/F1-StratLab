"""Exercise the Arcade strategy thread with a six-lap replay and local inference."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from threading import Event
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from src.arcade import strategy_context, strategy_setup
from src.arcade.strategy import SimConnector, SimulateRequestDTO, StrategyState

_TIMEOUT = 5.0
_TOTAL_LAPS = 6


@pytest.fixture
def offline_race(tmp_path, monkeypatch):
    """Keep replay and publication real on a machine without model assets."""
    race_dir = tmp_path / "raw" / "2025" / "Melbourne"
    race_dir.mkdir(parents=True)
    featured_dir = tmp_path / "processed"
    featured_dir.mkdir()
    laps = pd.DataFrame(
        [
            {
                "Driver": "NOR",
                "DriverNumber": "4",
                "LapNumber": lap,
                "LapTime_s": 89.0 + lap,
                "LapTime": pd.Timedelta(seconds=89 + lap),
                "Time": pd.Timedelta(seconds=90 * lap),
                "TrackStatus": "1",
                "Position": 1,
                "Compound": "MEDIUM",
                "TyreLife": lap,
                "Stint": 1,
                "PitInTime": pd.NaT,
                "Team": "McLaren",
            }
            for lap in range(1, _TOTAL_LAPS + 1)
        ]
    )
    laps.to_parquet(race_dir / "laps.parquet")
    laps.assign(GP_Name="Australia", Time_s=laps["Time"].dt.total_seconds()).to_parquet(
        featured_dir / "laps_featured_2025.parquet"
    )
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))

    def race_state_for_lap(lap_state, risk_tolerance, context):
        driver = lap_state["driver"]
        return SimpleNamespace(
            lap=lap_state["lap_number"],
            compound=driver["compound"],
            tyre_life=driver["tyre_life"],
            position=driver["position"],
            gap_ahead_s=None,
        )

    def run_strategy_pipeline(race_state, *args, **kwargs):
        recommendation = SimpleNamespace(
            action="STAY_OUT", reasoning=f"Hold at lap {race_state.lap}", confidence=0.8
        )
        return recommendation, {}

    monkeypatch.setattr(strategy_setup, "_warm_models", lambda profile: None)
    monkeypatch.setattr(strategy_setup, "load_radio_corpus", lambda *_: None)
    monkeypatch.setattr(strategy_context, "race_state_for_lap", race_state_for_lap)
    # Importing the real inference module reads the tire agent's model configuration.
    pipeline = ModuleType("src.arcade.strategy_pipeline")
    pipeline.run_strategy_pipeline = run_strategy_pipeline
    monkeypatch.setitem(sys.modules, pipeline.__name__, pipeline)
    return pipeline


def _request(*, lap_range=None, no_llm=False, year=2025, gp="Australia"):
    return SimulateRequestDTO(
        year=year,
        gp=gp,
        driver="NOR",
        team="McLaren",
        provider=None if no_llm else "lmstudio",
        no_llm=no_llm,
        lap_range=lap_range,
    )


def _join(connector: SimConnector) -> None:
    connector.join(timeout=_TIMEOUT)
    assert not connector.is_alive(), connector.name


@contextmanager
def _running(request, state, current_lap_provider=None):
    connector = SimConnector(request, state, current_lap_provider=current_lap_provider)
    connector.start()
    try:
        yield connector
    finally:
        connector.stop()
        _join(connector)


def _decision_laps(snapshot: dict) -> list[int]:
    return [decision["lap_number"] for decision in snapshot["history_tail"]]


def test_reused_explanation_identifies_its_lap_without_claiming_a_new_prompt(
    offline_race, monkeypatch
):
    monkeypatch.setenv("F1_STRAT_PROFILE", "rich")
    monkeypatch.setenv("F1_STRAT_RICH_CADENCE", "1")
    original = offline_race.run_strategy_pipeline

    def replay(*args, memory, **kwargs):
        memory.rich_cadence = SimpleNamespace(last_synthesis_lap=1)
        return original(*args, memory=memory, **kwargs)

    monkeypatch.setattr(offline_race, "run_strategy_pipeline", replay)
    state = StrategyState()
    with _running(_request(lap_range=(1, 2)), state) as connector:
        _join(connector)
    snapshot = state.snapshot_dict()
    assert _decision_laps(snapshot) == [1, 2]
    assert snapshot["latest"]["memory_block"] is None
    assert snapshot["wake_state"] == "awake · N31 explanation from L1"
    assert not connector._ready_for_inference(
        {"lap_number": 3, "driver": {"position": None}}, total_laps=10, sc_active=False
    )
    dormant = state.snapshot_dict()
    assert dormant["latest"]["lap_number"] == 2
    assert dormant["wake_state"].startswith("dormant · incomplete lap")
    assert "N31 explanation from L1" in dormant["wake_state"]


def test_stop_while_replay_is_paused_keeps_the_last_decision(offline_race):
    state = StrategyState()
    waiting = Event()

    def displayed_lap():
        latest, _, _ = state.snapshot()
        if latest is not None:
            waiting.set()
        return 1

    with _running(_request(), state, displayed_lap) as connector:
        assert waiting.wait(_TIMEOUT), state.snapshot()
        assert connector.is_alive()
        connector.stop()
        _join(connector)

    snapshot = state.snapshot_dict()
    assert _decision_laps(snapshot) == [1]
    assert snapshot["latest"]["lap_number"] == 1
    assert snapshot["error"] is None
    assert snapshot["finished"] is False


def test_resume_after_seek_skips_stale_laps_and_stops_at_selected_end(offline_race):
    state = StrategyState()
    playback_lap = 0
    waiting_to_start = Event()
    waiting_after_seek = Event()

    def displayed_lap():
        latest, _, _ = state.snapshot()
        if playback_lap == 0:
            waiting_to_start.set()
        if latest is not None and latest.lap_number == 4:
            waiting_after_seek.set()
        return playback_lap

    with _running(_request(lap_range=(1, 5)), state, displayed_lap) as connector:
        assert waiting_to_start.wait(_TIMEOUT), state.snapshot()
        assert state.snapshot() == (None, None, False)
        playback_lap = 4
        assert waiting_after_seek.wait(_TIMEOUT), state.snapshot()
        assert _decision_laps(state.snapshot_dict()) == [3, 4]
        assert connector.is_alive()
        playback_lap = 5
        _join(connector)

    snapshot = state.snapshot_dict()
    assert _decision_laps(snapshot) == [3, 4, 5]
    assert snapshot["latest"]["lap_time_s"] == 94.0
    assert snapshot["start"]["lap_end"] == 5
    assert snapshot["start"]["total_laps"] == _TOTAL_LAPS
    assert snapshot["error"] is None
    assert snapshot["finished"] is True


def test_manual_override_publishes_the_held_lap_and_can_be_turned_off(offline_race):
    state = StrategyState()
    playback_lap = 1
    dormant = Event()
    published = Event()

    def displayed_lap():
        snapshot = state.snapshot_dict()
        if snapshot["wake_state"] == "dormant · no admissible stop":
            dormant.set()
        if snapshot["latest"] is not None:
            published.set()
        return playback_lap

    with _running(_request(lap_range=(1, 2), no_llm=True), state, displayed_lap) as connector:
        assert dormant.wait(_TIMEOUT), state.snapshot()
        assert _decision_laps(state.snapshot_dict()) == []
        assert connector.toggle_manual_override() is True
        assert published.wait(_TIMEOUT), state.snapshot()
        snapshot = state.snapshot_dict()
        assert _decision_laps(snapshot) == [1]
        assert snapshot["wake_state"] == "awake · manual override"
        dormant.clear()
        assert connector.toggle_manual_override() is False
        playback_lap = 2
        # Wait until lap 2 is held before releasing its dormant wait.
        assert dormant.wait(_TIMEOUT), state.snapshot()
        playback_lap = 3
        _join(connector)

    snapshot = state.snapshot_dict()
    assert _decision_laps(snapshot) == [1]
    assert snapshot["error"] is None
    assert snapshot["finished"] is True


@pytest.mark.parametrize("manual", [False, True])
def test_stop_wins_when_playback_or_manual_wake_releases_a_lap(offline_race, monkeypatch, manual):
    state = StrategyState()
    waiting, release, inferred = Event(), Event(), Event()

    def displayed_lap():
        if not manual or state.snapshot_dict()["wake_state"].startswith("dormant · no"):
            waiting.set()
            assert release.wait(_TIMEOUT)
        return 1

    def unexpected_inference(*args, **kwargs):
        inferred.set()
        raise AssertionError("cancelled lap reached the pipeline")

    monkeypatch.setattr(offline_race, "run_strategy_pipeline", unexpected_inference)
    with _running(_request(lap_range=(1, 1), no_llm=manual), state, displayed_lap) as connector:
        try:
            assert waiting.wait(_TIMEOUT)
            connector.stop()
            if manual:
                connector.toggle_manual_override()
        finally:
            release.set()
        _join(connector)
    assert not inferred.is_set()
    assert state.snapshot_dict()["finished"] is False


def test_stop_discards_an_in_flight_result(offline_race, monkeypatch):
    state = StrategyState()
    evaluating, release = Event(), Event()
    run_strategy = offline_race.run_strategy_pipeline

    def delayed(*args, **kwargs):
        evaluating.set()
        assert release.wait(_TIMEOUT)
        return run_strategy(*args, **kwargs)

    monkeypatch.setattr(offline_race, "run_strategy_pipeline", delayed)
    with _running(_request(lap_range=(1, 1)), state) as connector:
        try:
            assert evaluating.wait(_TIMEOUT)
            connector.stop()
        finally:
            release.set()
        _join(connector)
    snapshot = state.snapshot_dict()
    assert snapshot["latest"] is None and not snapshot["history_tail"]
    assert not snapshot["finished"]


def test_inference_error_is_visible_until_the_next_successful_lap(offline_race, monkeypatch):
    state = StrategyState()
    playback_lap = 2
    failed = Event()
    run_strategy = offline_race.run_strategy_pipeline

    def fail_one_lap(race_state, *args, **kwargs):
        if race_state.lap == 2:
            raise RuntimeError("inference unavailable")
        return run_strategy(race_state, *args, **kwargs)

    def displayed_lap():
        _, error, _ = state.snapshot()
        if error is not None:
            failed.set()
        return playback_lap

    monkeypatch.setattr(offline_race, "run_strategy_pipeline", fail_one_lap)
    with _running(_request(lap_range=(1, 3)), state, displayed_lap) as connector:
        assert failed.wait(_TIMEOUT), state.snapshot()
        snapshot = state.snapshot_dict()
        assert snapshot["error"] == "lap 2: inference unavailable"
        assert snapshot["latest"]["lap_number"] == 1
        assert _decision_laps(snapshot) == [1]
        assert snapshot["finished"] is False
        playback_lap = 3
        _join(connector)

    snapshot = state.snapshot_dict()
    assert snapshot["error"] is None
    assert _decision_laps(snapshot) == [1, 3]
    assert snapshot["latest"]["lap_number"] == 3
    assert snapshot["finished"] is True


@pytest.mark.parametrize("cancel", [True, False])
def test_start_is_visible_during_warmup(offline_race, monkeypatch, cancel):
    state = StrategyState()
    warming = Event()
    release_warmup = Event()
    radio_started = Event()

    def warmup_models(profile):
        warming.set()
        assert release_warmup.wait(_TIMEOUT)

    def load_radio_corpus(year, gp, laps_df, cancelled, playback_driver):
        radio_started.set()

    monkeypatch.setattr(strategy_setup, "_warm_models", warmup_models)
    monkeypatch.setattr(strategy_setup, "load_radio_corpus", load_radio_corpus)
    with _running(_request(), state) as connector:
        try:
            assert warming.wait(_TIMEOUT), state.snapshot()
            snapshot = state.snapshot_dict()
            assert snapshot["start"]["driver"] == "NOR"
            assert snapshot["start"]["lap_end"] == _TOTAL_LAPS
            assert snapshot["latest"] is None
            assert snapshot["finished"] is False
            assert not radio_started.is_set()
            if cancel:
                connector.stop()
        finally:
            release_warmup.set()
        _join(connector)

    snapshot = state.snapshot_dict()
    if cancel:
        assert not radio_started.is_set() and not snapshot["finished"] and not snapshot["latest"]
        return
    assert radio_started.is_set()
    assert _decision_laps(snapshot) == list(range(1, _TOTAL_LAPS + 1))
    assert snapshot["latest"]["lap_number"] == _TOTAL_LAPS
    assert snapshot["error"] is None
    assert snapshot["finished"] is True


@pytest.mark.parametrize(
    ("year", "gp", "message"),
    [
        (2024, "Australia", "laps_featured_2024.parquet missing"),
        (2025, "Lusail", "race dir missing: Lusail"),
    ],
)
def test_missing_input_exits_with_an_error_before_publishing_start(offline_race, year, gp, message):
    state = StrategyState()
    with _running(_request(year=year, gp=gp), state) as connector:
        _join(connector)

    assert state.snapshot() == (None, message, False)
    assert state.snapshot_dict()["start"] is None


def test_fatal_playback_callback_error_is_reported_by_the_thread(offline_race):
    state = StrategyState()

    def displayed_lap():
        raise RuntimeError("playback unavailable")

    with _running(_request(), state, displayed_lap) as connector:
        _join(connector)

    assert state.snapshot() == (None, "driver error: playback unavailable", False)
    assert state.snapshot_dict()["start"]["driver"] == "NOR"
