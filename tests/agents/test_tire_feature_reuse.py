"""Verify N26 feature reuse and causal inputs during offline replay."""

from pathlib import Path

import pandas as pd
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

from tests.conftest import HAS_TIRE_MODELS

DATA = Path(__file__).resolve().parents[2] / "data"
RACE = DATA / "raw" / "2025" / "Lusail"
FEATURED = DATA / "processed" / "laps_featured_2025.parquet"


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_native_weather_ends_at_our_finish_even_if_a_rival_finishes_later():
    from src.agents.tire_agent import _weather_through

    laps = pd.DataFrame({"Driver": ["NOR", "PIA"], "Time": pd.to_timedelta([90, 110], unit="s")})
    weather = pd.DataFrame(
        {"Time": pd.to_timedelta([89, 90, 91], unit="s"), "AirTemp": [21, 22, 30]}
    )
    assert _weather_through(weather, laps, "NOR")["AirTemp"].tolist() == [21, 22]


@pytest.fixture(scope="module")
def lusail_race():
    if not (HAS_TIRE_MODELS and (RACE / "laps.parquet").is_file() and FEATURED.is_file()):
        pytest.skip("2025 Lusail replay, featured laps and tire bundles are required")

    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    race = RaceReplayEngine(RACE, "NOR", "McLaren", interval_seconds=0)
    states = {
        state["lap_number"]: state for state in race.replay() if state["lap_number"] in (12, 36)
    }
    laps = augment_featured_laps(pd.read_parquet(FEATURED), 2025, data_root=DATA)
    return states, _scope_laps_to_gp(laps, states[12])


@pytest.fixture(scope="module")
def lusail_lap(lusail_race):
    states, laps = lusail_race
    return states[12], laps


def _record_inputs(agent, monkeypatch):
    features = []
    scaled = []
    build = agent._build_stint_features
    scaler = agent.bundles["C2"]["scaler"]
    transform = scaler.transform

    def build_and_record(stint, compound, meta):
        features.append(tuple(stint["LapNumber"]))
        return build(stint, compound, meta)

    def transform_and_record(frame):
        scaled.append(len(frame))
        return transform(frame)

    monkeypatch.setattr(agent, "_build_stint_features", build_and_record)
    monkeypatch.setattr(scaler, "transform", transform_and_record)
    return features, scaled


@pytest.mark.data
@pytest.mark.parametrize("profile", ["fast", "no-llm"])
def test_current_and_fresh_inputs_are_built_once_per_call(lusail_lap, monkeypatch, profile):
    from src.strategy.inference import direct_models, no_llm

    if profile == "fast":
        agent = direct_models._tire_agent()

        def run():
            return direct_models.run_tire(*lusail_lap, profile="fast")
    else:
        agent = no_llm._get_tire_agent()
        monkeypatch.setattr(agent, "_react_agent", None)

        def run():
            return no_llm._tire_no_llm(*lusail_lap)

    features, scaled = _record_inputs(agent, monkeypatch)
    first = run()
    assert first.cumulative_deg_s is not None
    assert first.deg_cost_s is not None
    assert len(features) == 2
    current, fresh = features
    assert current[-1] == 12
    assert fresh == current[: len(fresh)]
    assert 0 < len(fresh) < len(current)
    assert scaled == [len(current), len(fresh)]

    assert run() == first
    assert features == [current, fresh, current, fresh]
    assert scaled == [len(current), len(fresh)] * 2


class _ScriptedChat(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.mark.data
@pytest.mark.parametrize("age_delta", [0, -1, 1])
def test_react_tools_share_only_matching_inputs(lusail_lap, monkeypatch, age_delta):
    from langchain.agents import create_agent

    from src.strategy.inference.direct_models import _tire_agent

    state, laps = lusail_lap
    agent = _tire_agent()
    driver, compound, age, gp = agent._prepare_from_state(state, laps)
    predict, cliff = agent._tools
    predict_args = {"driver": driver, "compound_id": compound, "tyre_life": age}
    cliff_args = {**predict_args, "tyre_life": age + age_delta}
    calls = [(predict, predict_args), (cliff, cliff_args)]
    reasoning = "Local replay."
    features, scaled = _record_inputs(agent, monkeypatch)
    expected_messages = [
        ToolMessage(content=tool.invoke(args), tool_call_id=tool.name) for tool, args in calls
    ]
    expected = agent._output_from_tools(expected_messages, compound, age, gp, reasoning)
    current, fresh, alternate = features
    expected_inputs = [current, fresh]
    if age_delta:
        expected_inputs.append(alternate)
    # Increasing the age tests a different request that still selects the same rows.
    assert (alternate == current) is (age_delta >= 0)
    features.clear()
    scaled.clear()

    model = _ScriptedChat(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": tool.name, "args": args, "id": tool.name} for tool, args in calls
                ],
            ),
            AIMessage(content=reasoning),
        ],
    )
    graph = create_agent(model=model, tools=agent._tools)
    monkeypatch.setattr(agent, "_react_agent", graph)

    assert agent.run_from_state(state, laps) == expected
    assert sorted(features) == sorted(expected_inputs)
    assert sorted(scaled) == sorted(len(rows) for rows in expected_inputs)


@pytest.mark.data
def test_lusail_lap_36_ignores_future_lap_times(lusail_race, monkeypatch):
    """The same observed race yields the same N26 inputs and strategy."""
    from torch import equal, get_rng_state

    from src.agents import tire_agent
    from src.agents.race_state_builder import build_race_state
    from src.strategy.inference import engine, no_llm

    states, full = lusail_race
    lap_state = states[36]
    race_state = build_race_state(lap_state, driver="NOR")
    prefix = full.loc[full["LapNumber"].le(36)].copy()
    perturbed = full.copy()
    future = perturbed["Driver"].eq("PIA") & perturbed["LapNumber"].eq(48)
    assert perturbed.loc[future, "LapTime_s"].item() == pytest.approx(83.062)
    perturbed.loc[future, "LapTime_s"] = 81.0

    agent = no_llm._get_tire_agent()
    build = agent._build_stint_features
    sample = tire_agent._sample_mc_predictions
    simulate = no_llm._run_mc_simulation
    features, dropout, pit_losses = [], [], []

    def record_features(*args, **kwargs):
        frame = build(*args, **kwargs)
        features.append(frame.copy())
        return frame

    def record_dropout(model, tensor, n_mc, seed, **kwargs):
        draws = sample(model, tensor, n_mc, seed, **kwargs)
        assert n_mc == len(draws) == 50
        assert seed == 42
        dropout.append(tuple(draws))
        return draws

    def record_simulation(*args, **kwargs):
        scores = simulate(*args, **kwargs)
        draws = kwargs["capture"]["pit_loss_s"]
        assert draws.shape == (500,)
        pit_losses.append(tuple(draws))
        return scores

    monkeypatch.setattr(agent, "_build_stint_features", record_features)
    monkeypatch.setattr(tire_agent, "_sample_mc_predictions", record_dropout)
    monkeypatch.setattr(no_llm, "_run_mc_simulation", record_simulation)

    def run(frame):
        features.clear()
        dropout.clear()
        pit_losses.clear()
        rng = get_rng_state()
        recommendation, outputs, _ = engine.run_lap(race_state, frame, lap_state, profile="no-llm")
        assert equal(rng, get_rng_state())
        assert features and len(dropout) == len(pit_losses) == 1
        tire = outputs["tire_out"]
        assert tire.cumulative_deg_s is not None and tire.deg_cost_s is not None
        result = (tire, recommendation.scenario_scores, recommendation.action)
        return tuple(features), result, dropout[0], pit_losses[0]

    expected_features, expected_result, expected_dropout, expected_pit_losses = run(prefix)
    actual = [
        (label, run(frame))
        for label, frame in (
            ("full race", full),
            ("perturbed future", perturbed),
            ("original restored", full),
        )
    ]
    for label, (actual_features, result, draws, losses) in actual:
        assert len(actual_features) == len(expected_features), label
        for observed, expected in zip(actual_features, expected_features, strict=True):
            pd.testing.assert_frame_equal(observed, expected, check_exact=True, obj=label)
        assert result == expected_result, label
        assert draws == expected_dropout, label
        assert losses == expected_pit_losses, label


def test_n26_features_follow_seek_and_same_size_correction(plan_agent_artifacts, monkeypatch):
    """Use the available laps and current stint after each seek or correction."""
    from src.agents.tire_agent import TireAgent, TireAgentConfig

    ratio = "lap_time_pct_of_race_fastest"
    monkeypatch.setattr(
        TireAgentConfig,
        "load_all_bundles",
        lambda self: {"C2": {"feature_names": ["LapNumber", ratio]}},
    )
    laps = pd.DataFrame(
        [
            ("NOR", 6, 2, 1, 95.0, "1"),
            ("PIA", 2, 1, 2, 92.0, "1"),
            ("NOR", 2, 1, 2, 96.0, "1"),
            ("VER", 6, 1, 6, 80.0, "1"),
            ("NOR", 4, 1, 4, 98.0, "1"),
            ("VER", 4, 1, 4, 85.0, "4"),
            ("PIA", 4, 1, 4, 90.0, "1"),
        ],
        columns=["Driver", "LapNumber", "Stint", "TyreLife", "LapTime_s", "TrackStatus"],
    ).assign(Compound="C2", SpeedFL=290.0, SpeedI1=280.0, SpeedI2=270.0, SpeedST=300.0)
    session = {"driver": "NOR", "gp_name": "Lusail", "team": "McLaren", "total_laps": 6}
    early = {
        "lap_number": 4,
        "session_meta": session,
        "driver": {"compound": "C2", "tyre_life": 4, "stint": 1},
        "rivals": [{"driver": "PIA"}, {"driver": "VER"}],
    }
    late = {
        "lap_number": 6,
        "session_meta": session,
        "driver": {"compound": "C2", "tyre_life": 1, "stint": 2},
        "rivals": [{"driver": "VER"}],
    }

    def build(agent, state):
        driver, compound, age, _ = agent._prepare_from_state(state, laps)
        stint = agent._get_driver_stint(driver, age)
        assert stint is not None
        return agent._build_stint_features(stint, compound, agent.session_meta)

    agent = TireAgent()
    initial = build(agent, early)
    assert initial["LapNumber"].tolist() == [2, 4]
    assert initial[ratio].tolist() == [96.0 / 90.0, 98.0 / 90.0]
    assert build(agent, late)[ratio].tolist() == [95.0 / 80.0]
    assert "not on track" in (agent._validate_driver_on_track("PIA") or "")
    pd.testing.assert_frame_equal(build(agent, early), initial, check_exact=True)
    assert agent._validate_driver_on_track("PIA") is None

    corrected = laps["Driver"].eq("PIA") & laps["LapNumber"].eq(4)
    laps.loc[corrected, "LapTime_s"] = 88.0
    assert build(agent, early)[ratio].tolist() == [96.0 / 88.0, 98.0 / 88.0]
    laps.loc[corrected, "LapTime_s"] = 90.0
    pd.testing.assert_frame_equal(build(agent, early), initial, check_exact=True)
    pd.testing.assert_frame_equal(build(TireAgent(), early), initial, check_exact=True)
