"""Check the final causal frame shared by the tyre, situation and pit state adapters."""

from copy import deepcopy
from types import SimpleNamespace

import pandas as pd
import pytest

from src.f1_strat_manager import laps_augment
from src.f1_strat_manager.weather_restore import WEATHER_COLUMNS


@pytest.fixture
def decision_inputs(tmp_path):
    raw = pd.DataFrame(
        {
            "Driver": "LEC",
            "LapNumber": range(1, 7),
            "Stint": [None, 1, 1, 1, 1, 2],
            "TyreLife": [None, 1, 2, None, 4, 2],
            "Compound": [None, "MEDIUM", "MEDIUM", "MEDIUM", "MEDIUM", "HARD"],
            "PitInTime": pd.to_timedelta([None, None, 3, None, None, None], unit="s"),
            "Time": pd.to_timedelta([1, 2, 3, 4, 5, 6], unit="min"),
            "TrackStatus": "1",
        }
    )
    race_dir = tmp_path / "raw" / "2025" / "Miami_Gardens"
    race_dir.mkdir(parents=True)
    raw.to_parquet(race_dir / "laps.parquet")
    pd.DataFrame(
        {
            "Time": pd.to_timedelta([100, 295, 301], unit="s"),
            "AirTemp": [20, 25, 99],
            "TrackTemp": [30, 35, 99],
            "Humidity": [40, 45, 99],
            "Rainfall": [False, False, True],
        }
    ).to_parquet(race_dir / "weather.parquet")
    featured = raw.drop(columns=["Time", "PitInTime", "TrackStatus"]).assign(
        GP_Name="Miami",
        Year=2025,
        Position=2,
        LapTime_s=[91, 90, 91, 92, 93, 60],
        **dict.fromkeys(laps_augment._RETROSPECTIVE_COLUMNS, 999),
    )
    other_gp = featured.assign(GP_Name="Lusail")
    augmented = laps_augment.augment_featured_laps(
        pd.concat([featured, other_gp], ignore_index=True), 2025, data_root=tmp_path
    )
    mixed = pd.concat([augmented, featured.assign(Year=2024)], ignore_index=True)
    mixed.attrs = augmented.attrs
    lap_state = {
        "lap_number": 5,
        "session_meta": {
            "driver": "LEC",
            "gp_name": "Miami Gardens",
            "year": 2025,
            "total_laps": 57,
        },
        "driver": {"compound": "INTERMEDIATE", "tyre_life": 4, "stint": 1},
    }
    return mixed, lap_state


def _tire_adapter(monkeypatch):
    from src.agents.tire_agent import TireAgent

    agent = TireAgent.__new__(TireAgent)
    agent.cfg = SimpleNamespace(cluster_for=lambda *_: -1, team_id_map={})
    agent.bundles = {}
    monkeypatch.setattr(agent, "_run_core", lambda *_: None)
    return agent


def _pit_adapter(monkeypatch):
    from src.agents.pit_strategy_agent import PitStrategyAgent, _parse_tool_outputs

    agent = PitStrategyAgent.__new__(PitStrategyAgent)
    monkeypatch.setattr(agent, "_run_core", lambda *_, **__: None)
    monkeypatch.setattr(agent, "_direct_tool_results", lambda *_: (_parse_tool_outputs([]), False))
    return agent


def _situation_adapter(monkeypatch):
    from src.agents.race_situation_agent import RaceSituationAgent

    agent = RaceSituationAgent()
    monkeypatch.setattr(agent, "_run_core", lambda *_: None)
    return agent


@pytest.mark.parametrize("make_agent", [_tire_adapter, _pit_adapter, _situation_adapter])
@pytest.mark.parametrize("method", ["run_direct_from_state", "run_from_state"])
@pytest.mark.usefixtures("plan_agent_artifacts")
def test_state_adapters_receive_the_final_causal_frame(
    decision_inputs, monkeypatch, make_agent, method
):
    laps, lap_state = decision_inputs
    original = laps.copy(deep=True)
    original_attrs = deepcopy(laps.attrs)
    agent = make_agent(monkeypatch)
    run = getattr(agent, method)
    run(lap_state, laps)

    observed = agent.laps_df
    assert observed["LapNumber"].tolist() == [1, 2, 3, 4, 5]
    assert observed["GP_Name"].unique().tolist() == ["Miami"]
    assert observed["Year"].unique().tolist() == [2025]
    assert observed.loc[observed.LapNumber.eq(5), "Compound"].item() == "MEDIUM"
    assert observed.loc[observed.LapNumber.eq(5), list(WEATHER_COLUMNS)].iloc[0].tolist() == [
        25,
        35,
        45,
        0,
    ]
    assert observed.attrs == {"decision_cutoff": ["Miami", 2025, "LEC", 5]}
    excluded = set(laps_augment._RETROSPECTIVE_COLUMNS) - {"FuelLoad"}
    assert excluded.isdisjoint(observed.columns)
    if make_agent is _tire_adapter:
        assert observed["FuelLoad"].iloc[-1] == round(1 - 5 / 57, 4)
    else:
        assert "FuelLoad" not in observed

    run(lap_state, observed)
    pd.testing.assert_frame_equal(agent.laps_df, observed)
    run({**lap_state, "lap_number": 6}, laps)
    assert agent.laps_df.loc[agent.laps_df.LapNumber.eq(5), "Compound"].item() == "HARD"
    run(lap_state, laps)
    pd.testing.assert_frame_equal(agent.laps_df, observed)
    pd.testing.assert_frame_equal(laps, original)
    assert laps.attrs == original_attrs
    assert {"decision_weather", "stint_correction_windows"} <= set(laps.attrs)


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_situation_tools_restore_stint_observations_at_the_requested_lap(
    decision_inputs, monkeypatch
):
    from src.agents.race_situation_agent import _compute_rcm_features

    class StopAtFeatures(Exception):
        pass

    laps, lap_state = decision_inputs
    laps = laps.query('GP_Name == "Miami" and Year == 2025')
    rivals = laps.loc[laps.Driver.eq("LEC")].assign(Driver="RUS", Compound="HARD", Position=1)
    grid = pd.concat([laps, rivals.loc[rivals.LapNumber.lt(6)]], ignore_index=True)
    lap_state = {
        **lap_state,
        "rivals": [{"driver": "SAI", "position": 1}],
        "rcm_history": (
            {"lap": 4, "available_lap": 5, "flag": "DOUBLE YELLOW", "scope": "SECTOR"},
            {"lap": 5, "available_lap": 6, "flag": "DOUBLE YELLOW", "scope": "SECTOR"},
        ),
    }
    agent = _situation_adapter(monkeypatch)
    tools = {tool.name: tool for tool in agent._tools}
    captured = {}

    def capture_overtake(driver, _rival, _recent, **_):
        captured["overtake"] = driver["Compound"]
        raise StopAtFeatures

    def capture_sc(history, lap, meta):
        driver_lap = history.Driver.eq("LEC") & history.LapNumber.eq(lap)
        captured["sc"] = history.loc[driver_lap, "Compound"].item()
        captured["air_temp"] = meta["AirTemp"]
        incidents = _compute_rcm_features(lap, meta, "1", "1")
        captured["yellows"] = (
            incidents["yellow_sectors_prev3"],
            incidents["yellow_sectors_this_lap"],
        )
        raise StopAtFeatures

    monkeypatch.setattr(agent, "_build_overtake_features", capture_overtake)
    monkeypatch.setattr(agent, "_build_sc_features", capture_sc)
    agent.run_from_state({**lap_state, "lap_number": 6, "weather": {"air_temp": 99}}, grid)
    current = agent.laps_df
    at_five = current.Driver.eq("LEC") & current.LapNumber.eq(5)
    assert current.loc[at_five, "Compound"].item() == "HARD"

    overtake = {"driver_x": "LEC", "driver_y": "RUS", "lap_number": 5}
    with pytest.raises(StopAtFeatures):
        tools["predict_overtake_tool"].invoke(overtake)
    with pytest.raises(StopAtFeatures):
        tools["predict_sc_tool"].invoke({"lap_number": 5})
    assert captured == {"overtake": "MEDIUM", "sc": "MEDIUM", "air_temp": 25, "yellows": (1, 0)}

    # A caller that supplies only the lap-6 projection cannot recover earlier values.
    agent.run_from_state({**lap_state, "lap_number": 6}, agent.laps_df)
    assert "REFUSED" in tools["predict_overtake_tool"].invoke(overtake)
    assert "REFUSED" in tools["predict_sc_tool"].invoke({"lap_number": 5})


@pytest.mark.parametrize("empty", [False, True])
@pytest.mark.usefixtures("plan_agent_artifacts")
def test_situation_keeps_clock_basis_with_no_driver_row_at_the_cutoff(
    decision_inputs, monkeypatch, empty
):
    laps, lap_state = decision_inputs
    laps = laps.assign(
        LapStartDate=pd.Timestamp("2025-05-04 18:00:00"),
        LapStartTime=pd.Timedelta(0),
        Time=pd.to_timedelta(laps["LapNumber"], unit="min"),
    )
    laps.loc[laps.LapNumber.eq(5), "Driver"] = "RUS"
    if empty:
        laps = laps.iloc[:0]
    events = [
        {
            "lap": 4,
            "time": "2025-05-04 18:04:00Z",
            "message": "DOUBLE YELLOW",
            "flag": "DOUBLE YELLOW",
        },
        {"lap": 5, "time": "2025-05-04 18:05:01Z", "event_type": "SAFETY_CAR_DEPLOYED"},
    ]
    agent = _situation_adapter(monkeypatch)
    agent.run_from_state({**lap_state, "rcm_events": events}, laps)
    assert agent.session_meta["rcm_history"]["available_lap"].tolist() == ([] if empty else [4])
    assert agent._pending_rcm_events == []


def test_missing_cutoff_and_empty_frames_are_finalized_without_the_season(decision_inputs):
    laps, _ = decision_inputs
    race = laps.query('GP_Name == "Miami" and Year == 2025')
    observed = laps_augment.decision_laps_at(race, 5, year=2025)
    unannotated = observed.copy()
    unannotated.attrs = {}
    for prefix, driver in ((observed.iloc[:0], "LEC"), (observed, "VER"), (unannotated, "LEC")):
        result = laps_augment.decision_weather_at(prefix, driver, 5, year=2025)
        assert result[list(WEATHER_COLUMNS)].isna().all().all()
        assert set(result.attrs) == {"decision_cutoff"}
        assert "lap_time_pct_of_race_fastest" not in result
        assert laps_augment.decision_weather_at(result, driver, 5, year=2025) is result


def test_same_season_imputed_speed_uses_the_observed_traps():
    laps = pd.DataFrame(
        {
            "LapNumber": [1, 2, 3],
            "mean_sector_speed": [999.0, 999.0, 242.0],
            "mean_sector_speed_imputed": [True, True, False],
            "SpeedI1": [200.0, None, 200.0],
            "SpeedI2": [230.0, 230.0, 230.0],
            "SpeedFL": [260.0, 260.0, 260.0],
        }
    )
    result = laps_augment.decision_weather_at(laps, "NOR", 3, year=2025)
    assert result.loc[0, "mean_sector_speed"] == 230.0
    assert pd.isna(result.loc[1, "mean_sector_speed"])
    assert result.loc[2, "mean_sector_speed"] == 242.0
    assert laps["mean_sector_speed"].iloc[0] == 999.0
