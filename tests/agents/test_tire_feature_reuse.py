"""Verify N26 input reuse with the real feature pipeline, scaler, and TCN."""

from pathlib import Path

import pandas as pd
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

from tests.conftest import skip_no_tire_models

DATA = Path(__file__).resolve().parents[2] / "data"
RACE = DATA / "raw" / "2025" / "Lusail"
FEATURED = DATA / "processed" / "laps_featured_2025.parquet"
pytestmark = [
    pytest.mark.data,
    skip_no_tire_models,
    pytest.mark.skipif(
        not (RACE / "laps.parquet").is_file() or not FEATURED.is_file(),
        reason="2025 Lusail replay and featured laps are required",
    ),
]


@pytest.fixture(scope="module")
def lusail_lap():
    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    race = RaceReplayEngine(RACE, "NOR", "McLaren", interval_seconds=0)
    state = next(state for state in race.replay() if state["lap_number"] == 12)
    laps = augment_featured_laps(pd.read_parquet(FEATURED), 2025, data_root=DATA)
    return state, _scope_laps_to_gp(laps, state)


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
