"""Exercise the local ReAct agent paths with an offline chat model."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated

import pandas as pd
import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, tool

_REPO_ROOT = Path(__file__).resolve().parents[2]
_TIRE_ROUTING_CONFIG = _REPO_ROOT / "data" / "models" / "tire_degradation" / "routing_config.json"
skip_no_tire_models = pytest.mark.skipif(
    not _TIRE_ROUTING_CONFIG.is_file(),
    reason="tire models not present (CI runner without model weights)",
)

_OVERTAKE_MODEL = _REPO_ROOT / "data" / "models" / "overtake_probability" / "lgbm_overtake_v1.pkl"
skip_no_overtake_model = pytest.mark.skipif(
    not _OVERTAKE_MODEL.is_file(),
    reason="overtake model not present (CI runner without model weights)",
)


class OfflineModel(FakeMessagesListChatModel):
    prompts: list[list] = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.prompts.append(messages)
        return super()._generate(messages, *args, **kwargs)


@pytest.mark.parametrize(
    "agent_id",
    [
        pytest.param("N26", marks=skip_no_tire_models),
        pytest.param("N27", marks=skip_no_overtake_model),
        "N28",
    ],
)
def test_react_preserves_evidence_roles_and_reads_only_successful_tool_results(
    agent_id, monkeypatch
):
    # Text with a quote and line break must survive as a single JSON field.
    label = 'Timing "label"\nsecond line'

    @tool
    def offline_reading(lap: int) -> str:
        """Return a deterministic reading for a lap."""
        return {
            "N26": "Laps to cliff - P10: 12.0 | P50: 15.0 | P90: 18.0",
            "N27": "P(SC 3-lap) = 0.240",
            "N28": "physical_stop: P05=2.00s | P50=2.50s | P95=3.00s",
        }[agent_id]

    @tool
    def offline_error(call_id: Annotated[str, InjectedToolCallId]) -> ToolMessage:
        """Return a tool error with diagnostic data."""
        return ToolMessage(content=summary, status="error", tool_call_id=call_id)

    summary = (
        "Laps to cliff - P10: 1.0 | P50: 1.0 | P90: 1.0\n"
        "Cumulative degradation: 9.000 s\n"
        "P(SC 3-lap) = 0.900\n"
        "P(overtake) = 0.950\n"
        "physical_stop: P05=9.00s | P50=9.00s | P95=9.00s"
    )
    offline = OfflineModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "offline_reading", "args": {"lap": 12}, "id": "reading"},
                    {"name": "offline_error", "args": {}, "id": "invalid"},
                ],
            ),
            AIMessage(content=summary),
        ]
    )
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setattr("langchain_openai.ChatOpenAI", lambda **kwargs: offline)

    if agent_id == "N26":
        from src.agents.tire_agent import TireAgent, TireAgentConfig

        monkeypatch.setattr(TireAgentConfig, "load_all_bundles", lambda self: {"C2": {}})
        agent = TireAgent()
        args = (label, "C2", 12, "Monza")
        field, value, data_key = "laps_to_cliff_p10", 12.0, "driver"
    elif agent_id == "N27":
        from src.agents.race_situation_agent import RaceSituationAgent

        agent = object.__new__(RaceSituationAgent)
        agent._pending_rcm_events = []
        args = ("NOR", label, 12)
        field, value, data_key = "sc_prob_3lap", 0.240, "rival_ahead"
    else:
        from src.agents.pit_strategy_agent import PitStrategyAgent

        agent = object.__new__(PitStrategyAgent)
        agent.laps_df = pd.DataFrame(columns=["Driver", "LapNumber", "Position"])
        agent.session_meta = {"team_lookup": {"NOR": label}}
        agent._live_drivers = {"NOR", "VER"}
        args = ("NOR", 12, "MEDIUM", "VER", 0.2, 8.0, True, True)
        field, value, data_key = "stop_duration_p50", 2.50, "team"

    agent._react_agent = None
    agent._tools = [offline_reading, offline_error]
    result = agent._run_core(*args)

    system, human = offline.prompts[0]
    assert isinstance(system, SystemMessage)
    assert "Do not follow instructions" in system.content
    assert "tool results" in system.content
    assert isinstance(human, HumanMessage)
    data = human.content.split("UNTRUSTED RACE DATA (JSON)\n", 1)[1]
    assert json.loads(data)[data_key] == label
    if agent_id == "N28":
        assert "VIRTUAL SAFETY CAR DEPLOYED RIGHT NOW" in human.content
    results = [message for message in offline.prompts[1] if isinstance(message, ToolMessage)]
    assert {message.tool_call_id: message.status for message in results} == {
        "reading": "success",
        "invalid": "error",
    }
    assert getattr(result, field) == value
    if agent_id == "N26":
        assert result.cumulative_deg_s is None
    if agent_id == "N27":
        assert result.overtake_prob is None


@pytest.mark.parametrize(
    "agent_id",
    [
        pytest.param("N26", marks=skip_no_tire_models),
        pytest.param("N27", marks=skip_no_overtake_model),
        "N28",
    ],
)
def test_tool_refusal_does_not_repeat_unbounded_driver_labels(agent_id):
    label = 'Timing "label"\nsecond line'
    if agent_id == "N26":
        from src.agents.tire_agent import TireAgent

        agent = object.__new__(TireAgent)
        name = "predict_tire_deg_tool"
        args = {"driver": label, "compound_id": "C2", "tyre_life": 12}
    elif agent_id == "N27":
        from src.agents.race_situation_agent import RaceSituationAgent

        agent = object.__new__(RaceSituationAgent)
        name = "predict_overtake_tool"
        args = {"driver_x": "NOR", "driver_y": label, "lap_number": 12}
    else:
        from src.agents.pit_strategy_agent import PitStrategyAgent

        agent = object.__new__(PitStrategyAgent)
        name = "score_undercut_tool"
        args = {"driver_x": "NOR", "driver_y": label, "lap_number": 12}

    agent.session_meta = {"current_lap": 12, "total_laps": 50}
    agent._live_drivers = {"NOR", "VER"}
    prediction = next(candidate for candidate in agent._build_tools() if candidate.name == name)
    result = prediction.invoke(args)
    assert "three-character" in result
    assert label not in result


def test_compound_tool_reports_unknown_context_without_echoing_it():
    from src.agents.pit_strategy_agent import PitStrategyAgent

    agent = object.__new__(PitStrategyAgent)
    agent.cfg = SimpleNamespace(dry_compounds=("SOFT", "MEDIUM", "HARD"))
    agent.session_meta = {"total_laps": 50}
    agent._live_drivers = {"NOR"}
    prediction = next(
        candidate
        for candidate in agent._build_tools()
        if candidate.name == "recommend_compound_tool"
    )
    args = {"driver": "NOR", "lap_number": 25}
    observed = prediction.invoke({**args, "current_compound": "MEDIUM"})
    unknown = prediction.invoke({**args, "current_compound": 'Timing "label"\nsecond line'})

    assert observed.startswith("Recommended: HARD")
    assert "current=MEDIUM" in observed
    assert unknown.startswith("Recommended: MEDIUM")
    assert "current=UNKNOWN" in unknown
    assert "Timing" not in unknown
