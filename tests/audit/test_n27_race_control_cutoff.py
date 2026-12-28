"""N27 scores with the race-control evidence available at the requested lap."""

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

DATA = Path(__file__).resolve().parents[2] / "data"
pytestmark = [
    pytest.mark.data,
    pytest.mark.skipif(
        not all(
            (DATA / name).is_file()
            for name in (
                "models/overtake_probability/lgbm_overtake_v1.pkl",
                "models/safety_car_probability/lgbm_sc_v1.pkl",
                "processed/circuit_clustering/circuit_clusters_k4.parquet",
                "processed/sc_labeled/sc_labeled_2023_2025.parquet",
            )
        ),
        reason="requires the local N27 model artifacts",
    ),
]

LAP = 5
LAP_SECONDS = 90
CUTOFF = LAP * LAP_SECONDS
ORIGIN = pd.Timestamp("2025-03-01 12:00:00")
META = {"gp_name": "Sakhir", "event_name": "Bahrain Grand Prix", "year": 2025}
REPLAY_COLUMNS = {
    "Lap": "lap_number",
    "Time": "date",
    "Flag": "flag",
    "Scope": "scope",
    "Message": "message",
    "Category": "category",
}


@pytest.fixture
def laps(request):
    rows = []
    total_laps = getattr(request, "param", 8)
    for lap in range(1, total_laps + 1):
        for position, driver in enumerate(("NOR", "PIA", "LEC"), 1):
            finish = pd.Timedelta(seconds=lap * LAP_SECONDS + position - 1)
            start = finish - pd.Timedelta(seconds=LAP_SECONDS)
            rows.append(
                {
                    "Driver": driver,
                    "DriverNumber": position,
                    "GP_Name": META["gp_name"],
                    "LapNumber": lap,
                    "Time": finish,
                    "LapStartTime": start,
                    "LapStartDate": ORIGIN + start,
                    "LapTime": pd.Timedelta(seconds=LAP_SECONDS + (lap % 3) * position / 10),
                    "Position": position,
                    "Compound": "MEDIUM",
                    "TyreLife": lap,
                    "Stint": 1,
                    "TrackStatus": "2" if lap == LAP else "1",
                    "IsAccurate": True,
                }
            )
    return pd.DataFrame(rows)


def _event(
    lap, elapsed, *, flag="", scope="Track", message="STOPPED CAR ON TRACK", category="Other"
):
    return {
        "Lap": lap,
        "Time": ORIGIN + pd.Timedelta(seconds=elapsed) if elapsed is not None else pd.NaT,
        "Flag": flag,
        "Scope": scope,
        "Message": message,
        "Category": category,
    }


def _yellow(lap, elapsed):
    return _event(
        lap,
        elapsed,
        flag="DOUBLE YELLOW",
        scope="Sector",
        message="DOUBLE YELLOW IN SECTOR 1",
        category="Flag",
    )


class ScoringPaths:
    """Run the actual SC tool and record the feature row sent to the model."""

    def __init__(self, laps, monkeypatch):
        from langchain_core.messages import ToolMessage

        from src.agents.race_situation_agent import RaceSituationAgent

        self.laps = laps
        self.total_laps = int(laps["LapNumber"].max())
        self.agent = RaceSituationAgent()
        self.tool = next(tool for tool in self.agent._tools if tool.name == "predict_sc_tool")
        build_features = self.agent._build_sc_features

        def capture(*args, **kwargs):
            features = build_features(*args, **kwargs)
            self.features = features.copy(deep=True)
            return features

        def invoke(_payload):
            result = self.tool.invoke({"lap_number": self.agent._current_lap})
            return {"messages": [ToolMessage(content=result, tool_call_id=self.tool.name)]}

        monkeypatch.setattr(self.agent, "_build_sc_features", capture)
        monkeypatch.setattr(self.agent, "get_react_agent", lambda: SimpleNamespace(invoke=invoke))

    def native(self, messages=(), *, lap=LAP, events=(), weather=None, origin=ORIGIN):
        from fastf1.core import Laps

        frame = pd.DataFrame.from_records(messages, columns=list(REPLAY_COLUMNS))
        session = SimpleNamespace(
            laps=Laps(self.laps),
            weather_data=weather if weather is not None else pd.DataFrame(),
            total_laps=self.total_laps,
            race_control_messages=frame,
            t0_date=origin,
        )
        self.features = None
        output = self.agent.run(
            {
                **META,
                "session": session,
                "driver": "NOR",
                "lap_number": lap,
                "rcm_events": list(events),
            }
        )
        assert self.features is not None, "native SC scoring did not build a feature row"
        return self.features, output

    def replay(self, messages=(), *, lap=LAP):
        context = self.replay_context(messages)
        for step in range(1, lap):
            context.collect(step)
        return self.score_context(context, lap)

    def replay_context(self, messages):
        from src.arcade.strategy_context import ReplayContext
        from src.nlp.radio_runner import RadioPipelineRunner

        frame = pd.DataFrame.from_records(messages, columns=list(REPLAY_COLUMNS))
        replay_messages = frame.rename(columns=REPLAY_COLUMNS)
        replay_messages["date"] = pd.to_datetime(replay_messages["date"], utc=True)
        # Inject corpus frames at the loaders and bypass the transcript cache.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(RadioPipelineRunner, "_load_radios_parquet", lambda *_: pd.DataFrame())
            patch.setattr(RadioPipelineRunner, "_load_rcm_parquet", lambda *_: replay_messages)
            patch.setattr("src.nlp.radio_runner.read_transcripts", lambda *_, **__: {})
            runner = RadioPipelineRunner(
                META["year"],
                META["gp_name"],
                self.laps,
                DATA,
                eager_transcribe=False,
                disable_transcription=True,
                playback_driver="NOR",
            )
        return ReplayContext(runner)

    def score_context(self, context, lap):
        _, events = context.collect(lap)
        return self._state(events, lap, history=getattr(events, "history", ()))

    def plain(self, messages, *, lap):
        columns = {**REPLAY_COLUMNS, "Lap": "lap", "Time": "time"}
        events = [{target: row[source] for source, target in columns.items()} for row in messages]
        return self._state(events, lap)

    def _state(self, events, lap, *, history=()):
        from src.agents.strategy_orchestrator import _to_rcm_event
        from src.simulation.race_state_manager import RaceStateManager

        manager = RaceStateManager(
            self.laps,
            driver_code="NOR",
            team="McLaren",
            gp_name="Sakhir",
            scheduled_laps=self.total_laps,
        )
        state = manager.get_lap_state(lap)
        state["session_meta"].update(META)
        state["rcm_events"] = [_to_rcm_event(event) for event in events]
        if history:
            state["rcm_history"] = history
        self.features = None
        output = self.agent.run_direct_from_state(state, self.laps)
        assert self.features is not None, "replay SC scoring did not build a feature row"
        return self.features, output


@pytest.fixture
def scoring(laps, monkeypatch):
    return ScoringPaths(laps, monkeypatch)


def _assert_same_score(actual, expected):
    actual_features, actual_output = actual
    expected_features, expected_output = expected
    pd.testing.assert_frame_equal(actual_features, expected_features, check_exact=True)
    assert actual_output.sc_prob_3lap == expected_output.sc_prob_3lap
    assert actual_output.sc_currently_active == expected_output.sc_currently_active
    assert actual_output.vsc_active == expected_output.vsc_active


@pytest.mark.parametrize(
    "later",
    [
        pytest.param(
            _event(LAP + 1, None, flag="YELLOW", message="CAR STOPPED", category="Flag"),
            id="next-lap-stopped-car",
        ),
        pytest.param(
            _event(LAP + 2, None, flag="YELLOW", message="CAR STOPPED", category="Flag"),
            id="two-laps-ahead-control",
        ),
        pytest.param(_yellow(LAP, CUTOFF + 1), id="late-current-sector"),
        pytest.param(_yellow(LAP - 1, CUTOFF + 1), id="late-backfilled-sector"),
        pytest.param(_yellow(None, CUTOFF + 1), id="late-without-lap"),
    ],
)
def test_native_later_rcm_leaves_decision_unchanged(scoring, later):
    expected = scoring.native()
    _assert_same_score(scoring.native([later]), expected)


def test_native_uses_before_cutoff_timestamp_when_lap_is_missing(scoring):
    features, _ = scoring.native([_event(None, CUTOFF - 1)])
    assert features["had_incident_msg"].item() == 1


def test_current_yellow_does_not_create_a_previous_lap_incident(scoring):
    features, _ = scoring.native([_yellow(LAP, CUTOFF - 1)])
    assert features["yellow_sectors_this_lap"].item() == 1
    assert features["incident_escalation"].item() == 0


@pytest.mark.parametrize("source", ["native", "replay"])
def test_rcm_history_and_current_sectors_survive_cutoff(scoring, source):
    messages = [
        _yellow(LAP - 2, CUTOFF - 185),
        _event(LAP - 1, CUTOFF - 95),
        _yellow(LAP, CUTOFF),
    ]
    features, _ = getattr(scoring, source)(messages)
    assert features["had_incident_msg"].item() == 1
    assert features["yellow_sectors_this_lap"].item() == 1
    assert features["yellow_sectors_prev3"].item() == 1
    assert features["rcm_incident_count_prev3"].item() == 2


def test_native_and_replay_agree_with_comparable_rcm_history(scoring):
    messages = [_yellow(LAP - 1, CUTOFF - 95), _event(LAP, CUTOFF - 1)]
    _assert_same_score(scoring.replay(messages), scoring.native(messages))


def test_replay_late_sector_does_not_change_available_history(scoring):
    history = [_yellow(LAP - 1, CUTOFF - 95)]
    expected = scoring.replay(history)
    _assert_same_score(scoring.replay([*history, _yellow(LAP, CUTOFF + 1)]), expected)


def test_native_sc_tool_uses_its_requested_lap_after_advancing(scoring):
    early_lap = LAP - 1
    expected, _ = scoring.native(lap=early_lap)
    original_response = scoring.tool.invoke({"lap_number": early_lap})

    scoring.native([_event(LAP, CUTOFF - 1)])
    historical_response = scoring.tool.invoke({"lap_number": early_lap})
    pd.testing.assert_frame_equal(scoring.features, expected, check_exact=True)
    assert historical_response.split(" | ", 1)[0] == original_response.split(" | ", 1)[0]


def test_native_weather_uses_the_requested_drivers_lap_finish(scoring):
    weather = pd.DataFrame(
        {
            "Time": pd.to_timedelta([CUTOFF, CUTOFF - 90, CUTOFF + 1], unit="s"),
            "AirTemp": [22.0, 20.0, 40.0],
            "TrackTemp": [34.0, 30.0, 65.0],
            "Humidity": [54.0, 50.0, 90.0],
        }
    )
    expected = scoring.native(weather=weather.iloc[:2])
    _assert_same_score(scoring.native(weather=weather), expected)
    features, _ = expected
    assert features["track_temp"].item() == 32.0
    assert features["air_temp"].item() == 21.0
    assert features["humidity"].item() == 52.0
    assert features["track_temp_delta"].item() == 2.0
    early_response = scoring.tool.invoke({"lap_number": LAP})

    advanced, _ = scoring.native(lap=LAP + 1, weather=weather)
    assert advanced["track_temp"].item() == 43.0
    assert scoring.tool.invoke({"lap_number": LAP}) == early_response
    pd.testing.assert_frame_equal(scoring.features, features, check_exact=True)


def test_native_sc_scoring_handles_unmeasured_lap_times(scoring):
    scoring.laps["LapTime"] = pd.NaT
    features, _ = scoring.native()
    assert features["lap_time_mean_z"].item() == 0.0
    assert features["lap_time_trend_5"].item() == 1.0
    assert "fastest_lap_s" not in scoring.agent.session_meta


def test_replay_seek_and_restart_restore_rcm_evidence(laps, monkeypatch):
    messages = [_yellow(LAP, CUTOFF - 1)]
    reused = ScoringPaths(laps, monkeypatch)
    prefix = reused.replay(lap=LAP - 1)
    context = reused.replay_context(messages)
    for step in range(1, LAP):
        context.collect(step)
    after_incident = reused.score_context(context, LAP)
    fresh = ScoringPaths(laps, monkeypatch)
    _assert_same_score(reused.score_context(context, LAP - 1), prefix)
    _assert_same_score(fresh.replay(messages, lap=LAP - 1), prefix)
    _assert_same_score(reused.score_context(context, LAP), after_incident)
    assert after_incident[0]["yellow_sectors_this_lap"].item() == 1


def _score_deployment(scoring, source, vehicle, lap, elapsed):
    message = _event(lap, elapsed, message=f"{vehicle} DEPLOYED", category="SafetyCar")
    if source == "replay":
        return scoring.replay([message])
    # Native callers can also pass message-shaped RCM events to the rules override.
    event = {
        "lap": lap,
        "time": message["Time"],
        "message": message["Message"],
        "scope": message["Scope"],
        "category": message["Category"],
    }
    return scoring.native([message], events=[event])


@pytest.mark.parametrize("vehicle", ["SAFETY CAR", "VIRTUAL SAFETY CAR"], ids=["sc", "vsc"])
@pytest.mark.parametrize("source", ["native", "replay"])
@pytest.mark.parametrize(
    ("lap", "elapsed"),
    [(LAP + 1, CUTOFF + 5), (LAP, CUTOFF + 1)],
    ids=["future-lap", "after-cutoff"],
)
def test_future_neutralisation_leaves_prediction_unchanged(scoring, source, vehicle, lap, elapsed):
    expected = getattr(scoring, source)()
    _assert_same_score(_score_deployment(scoring, source, vehicle, lap, elapsed), expected)


@pytest.mark.parametrize("vehicle", ["SAFETY CAR", "VIRTUAL SAFETY CAR"], ids=["sc", "vsc"])
@pytest.mark.parametrize(
    ("source", "lap", "elapsed"),
    [("native", LAP, CUTOFF - 1), ("replay", LAP - 1, CUTOFF - 95)],
    ids=["native-valid-deployment", "replay-persisted-deployment"],
)
def test_available_neutralisation_still_overrides_prediction(
    scoring, vehicle, source, lap, elapsed
):
    _, output = _score_deployment(scoring, source, vehicle, lap, elapsed)
    assert output.sc_currently_active
    assert output.vsc_active is (vehicle == "VIRTUAL SAFETY CAR")
    assert output.sc_prob_3lap == 1.0


@pytest.mark.parametrize(
    ("vehicle", "ending", "active_on_end"),
    [
        ("SAFETY CAR", "SAFETY CAR IN THIS LAP", True),
        ("VIRTUAL SAFETY CAR", "VIRTUAL SAFETY CAR ENDING", False),
    ],
    ids=["sc", "vsc"],
)
@pytest.mark.parametrize("laps", [18], indirect=True)
def test_plain_rcm_window_tracks_neutralisation_through_end_and_seek(
    scoring, vehicle, ending, active_on_end
):
    lap = 10
    cutoff = lap * LAP_SECONDS
    deployment = _event(lap - 1, None, message=f"{vehicle} DEPLOYED", category="SafetyCar")
    yellow = _yellow(lap - 1, cutoff - LAP_SECONDS)
    current_sector = _yellow(lap, cutoff)
    release = _event(lap, cutoff + 1, message=ending, category="SafetyCar")
    future_sector = _yellow(lap + 1, cutoff + LAP_SECONDS)
    prefix = [deployment, yellow, current_sector]
    full = [*prefix, release, future_sector]

    _, quiet = scoring.plain([deployment], lap=lap)
    assert quiet.sc_currently_active
    assert quiet.vsc_active is (vehicle == "VIRTUAL SAFETY CAR")
    assert quiet.sc_prob_3lap == 1.0
    first = scoring.plain(prefix, lap=lap)
    features, output = first
    assert output.sc_currently_active
    assert output.vsc_active is (vehicle == "VIRTUAL SAFETY CAR")
    assert output.sc_prob_3lap == 1.0
    assert output.overtake_prob == 0.0
    assert features["had_incident_msg"].item() == 1
    assert features["yellow_sectors_this_lap"].item() == 1
    assert features["yellow_sectors_prev3"].item() == 1
    assert features["rcm_incident_count_prev3"].item() == 1
    _assert_same_score(scoring.plain(full, lap=lap), first)
    _assert_same_score(scoring.replay(full, lap=lap), first)

    end = scoring.plain(full, lap=lap + 1)
    assert end[1].sc_currently_active is active_on_end
    _assert_same_score(scoring.replay(full, lap=lap + 1), end)
    after_end = scoring.plain(full, lap=lap + 2)
    assert not after_end[1].sc_currently_active
    _assert_same_score(scoring.replay(full, lap=lap + 2), after_end)
    _assert_same_score(scoring.plain(full, lap=lap - 2), scoring.plain([], lap=lap - 2))
    _assert_same_score(scoring.plain(full, lap=lap), first)
    assert not scoring.plain([], lap=lap)[1].sc_currently_active


@pytest.mark.parametrize("laps", [18], indirect=True)
def test_plain_rcm_window_cannot_refresh_an_old_deployment(scoring):
    deployment = _event(9, None, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    assert scoring.plain([deployment], lap=16)[1].sc_currently_active
    assert not scoring.plain([deployment], lap=17)[1].sc_currently_active


@pytest.mark.parametrize("source", ["native", "replay"])
@pytest.mark.parametrize("gap", ["initial", "mid-race", "missing-first-row"])
def test_future_messages_cannot_enter_history_through_a_clock_gap(scoring, source, gap):
    if gap == "missing-first-row":
        scoring.laps = scoring.laps.loc[scoring.laps.LapNumber > 1]
        source_lap = 1
    else:
        first_missing = 1 if gap == "initial" else LAP - 2
        scoring.laps.loc[scoring.laps.LapNumber.between(first_missing, LAP - 1), "Time"] = pd.NaT
        source_lap = LAP - 1

    score = getattr(scoring, source)
    expected = score()
    deployment = _event(source_lap, CUTOFF + 1, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    yellow = _yellow(source_lap, CUTOFF + 1)
    _assert_same_score(score([deployment, yellow]), expected)
    assert scoring.agent.session_meta.get("rcm_history", pd.DataFrame()).empty


@pytest.mark.parametrize("source", ["native", "replay"])
@pytest.mark.parametrize("elapsed", [CUTOFF - 1, CUTOFF], ids=["before", "equal"])
def test_first_clocked_lap_delivers_prior_labeled_evidence(scoring, source, elapsed):
    scoring.laps.loc[scoring.laps.LapNumber < LAP, "Time"] = pd.NaT
    deployment = _event(LAP - 1, elapsed, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    features, output = getattr(scoring, source)([deployment, _yellow(LAP - 1, elapsed)])
    assert features["had_incident_msg"].item() == 1
    assert features["incident_escalation"].item() == 0
    assert features["yellow_sectors_prev3"].item() == 1
    assert scoring.agent.session_meta["rcm_history"]["available_lap"].tolist() == [LAP, LAP]
    assert output.sc_currently_active
    assert output.sc_prob_3lap == 1.0


@pytest.mark.parametrize("source", ["native", "replay"])
def test_initial_gap_stays_a_gap_when_future_finishes_are_removed(scoring, source):
    decision = LAP - 1
    scoring.laps.loc[scoring.laps.LapNumber <= decision, "Time"] = pd.NaT
    score = getattr(scoring, source)
    deployment = _event(decision, CUTOFF, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    expected = score(lap=decision)
    _assert_same_score(score([deployment], lap=decision), expected)

    scoring.laps = scoring.laps.loc[scoring.laps.LapNumber <= decision]
    _assert_same_score(score([deployment], lap=decision), expected)


@pytest.mark.parametrize("source", ["native", "replay"])
def test_mid_race_gap_keeps_deployment_when_timed_release_is_pending(scoring, source):
    scoring.laps.loc[scoring.laps.LapNumber.eq(LAP), "Time"] = pd.NaT
    deploy_at = CUTOFF - LAP_SECONDS
    deployment = _event(LAP - 1, deploy_at, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    release = _event(LAP, CUTOFF + 1, message="SAFETY CAR IN THIS LAP", category="SafetyCar")
    score = getattr(scoring, source)

    _, active = score([deployment, release])
    assert active.sc_currently_active
    assert active.sc_prob_3lap == 1.0
    assert scoring.agent.session_meta["rcm_history"]["available_lap"].tolist() == [LAP - 1]

    score([deployment, release], lap=LAP + 1)
    assert scoring.agent.session_meta["rcm_history"]["available_lap"].tolist() == [LAP - 1, LAP + 1]
    _, inactive = score([deployment, release], lap=LAP + 2)
    assert not inactive.sc_currently_active


@pytest.mark.parametrize("source", ["native", "replay"])
def test_missing_event_time_keeps_prior_lap_evidence(scoring, source):
    scoring.laps.loc[scoring.laps.LapNumber.eq(LAP), "Time"] = pd.NaT
    features, _ = getattr(scoring, source)([_yellow(LAP - 1, None), _yellow(LAP, None)])
    assert features["had_incident_msg"].item() == 1
    assert features["yellow_sectors_this_lap"].item() == 0
    assert scoring.agent.session_meta["rcm_history"]["available_lap"].tolist() == [LAP]


@pytest.mark.parametrize("source", ["native", "replay"])
def test_clockless_source_uses_lap_labels(scoring, source):
    scoring.laps = scoring.laps.drop(columns=["LapStartDate", "LapStartTime"])
    deployment = _event(LAP, CUTOFF + 1, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    messages = [
        deployment,
        _yellow(LAP - 1, None),
        _yellow(None, CUTOFF),
        _yellow(LAP + 1, CUTOFF),
    ]

    if source == "replay":
        features, output = scoring.replay(messages)
    else:
        features, output = scoring.native(messages, origin=None)
    assert output.sc_currently_active
    assert output.sc_prob_3lap == 1.0
    assert features["yellow_sectors_this_lap"].item() == 0
    assert features["yellow_sectors_prev3"].item() == 1
    assert scoring.agent.session_meta["rcm_history"]["lap"].tolist() == [LAP, LAP - 1]


@pytest.mark.parametrize("source", ["native", "replay"])
def test_utc_schema_defers_timed_evidence_before_first_anchor(scoring, source):
    scoring.laps.loc[scoring.laps.LapNumber <= LAP, "LapStartDate"] = pd.NaT
    deployment = _event(LAP, CUTOFF + 1, message="SAFETY CAR DEPLOYED", category="SafetyCar")
    score = getattr(scoring, source)
    options = {"origin": None} if source == "native" else {}
    expected = score(**options)
    _assert_same_score(score([deployment], **options), expected)

    # Truncation removes the first UTC anchor while keeping the clock schema.
    scoring.laps = scoring.laps.loc[scoring.laps.LapNumber <= LAP]
    _assert_same_score(score([deployment], **options), expected)
    assert scoring.agent.session_meta.get("rcm_history", pd.DataFrame()).empty


@pytest.mark.parametrize("basis", ["origin", "date-columns", "legacy"])
def test_missing_playback_driver_preserves_clock_basis(laps, basis):
    from src.nlp.rcm_state import decision_times, schedule_rcm

    if basis != "date-columns":
        # A relative start time alone does not establish a UTC clock.
        laps = laps.drop(columns="LapStartDate")
    origin = ORIGIN if basis == "origin" else None
    cutoffs = decision_times(laps, "ABSENT", origin)
    assert cutoffs.empty

    rows = pd.DataFrame({"lap": [1, 1], "time": [ORIGIN, pd.NaT]})
    scheduled = schedule_rcm(rows, cutoffs, 2)
    assert scheduled["available_lap"].tolist() == ([1, 2] if basis == "legacy" else [2])
