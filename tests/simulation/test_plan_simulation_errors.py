"""Exercise two-lap simulator and Arcade runs with synthetic inference failures."""

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.f1_strat_manager.chatgpt_auth import ChatGPTAuthError
from src.f1_strat_manager.chatgpt_credentials import CredentialStore
from src.f1_strat_manager.chatgpt_responses import ChatGPTResponsesError
from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope, require_plan_selection
from src.simulation import replay_engine
from src.strategy.inference.parallel import AlwaysOnStageError


class TwoLapReplay:
    """Provide two complete laps without reading race files."""

    total_laps = 2

    def __init__(self, *_args, **_kwargs):
        pass

    def replay(self):
        """Yield both laps as eligible strategy inputs."""
        for lap in (1, 2):
            yield {
                "lap_number": lap,
                "driver": {"position": 1, "tyre_life": lap, "lap_time_s": 90.0},
            }


@pytest.fixture(
    params=[
        ("chatgpt", "quota", 1),
        ("chatgpt", "auth", 1),
        ("chatgpt", "http-auth", 1),
        ("chatgpt", "rate-limit", 2),
        ("openai", "quota", 2),
    ],
    ids=["wrapped-quota", "wrapped-auth", "http-auth", "transient-429", "legacy"],
)
def failing_inference(request, monkeypatch, plan_agent_artifacts):
    provider, failure, expected_calls = request.param
    selected = PlanSelection("c" * 64, "synthetic-model")
    attempted = []
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("F1_LLM_PROVIDER", provider)
    monkeypatch.setenv("F1_CHATGPT_LOCAL", "1")
    monkeypatch.setenv("F1_COMPOSE", "0")
    monkeypatch.setenv("F1_HOST", "127.0.0.1")
    monkeypatch.delenv("F1_STRAT_COMPUTE_WARMUP", raising=False)
    monkeypatch.delenv("F1_CHATGPT_CONNECTION_ID", raising=False)
    monkeypatch.delenv("F1_CHATGPT_MODEL", raising=False)

    def forbid_saved_selection(*_args, **_kwargs):
        pytest.fail("the simulator must use the scoped synthetic plan")

    monkeypatch.setattr(CredentialStore, "__init__", forbid_saved_selection)

    def call(_state, _laps, lap_state, **_kwargs):
        attempted.append(lap_state["lap_number"])
        if provider == "chatgpt":
            assert require_plan_selection() == selected
        if failure == "quota":
            quota = ChatGPTResponsesError(
                "Synthetic HTTP failure", status_code=429, error_code="insufficient_quota"
            )
            raise AlwaysOnStageError("N27", quota) from quota
        if failure == "auth":
            try:
                raise ChatGPTAuthError("Synthetic authorization failure")
            except ChatGPTAuthError:
                raise RuntimeError("Synthetic stage failure")
        if failure == "http-auth":
            raise ChatGPTResponsesError("Synthetic HTTP failure", status_code=403)
        raise ChatGPTResponsesError(
            "Synthetic HTTP failure", status_code=429, error_code="rate_limit_exceeded"
        )

    return SimpleNamespace(
        provider=provider,
        selected=selected,
        attempted=attempted,
        expected_laps=list(range(1, expected_calls + 1)),
        call=call,
    )


def test_simulator_stops_after_terminal_plan_failure(monkeypatch, tmp_path, failing_inference):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "src" / "telemetry"))
    from backend.services.simulation import simulator

    from src.strategy.inference import engine

    run = failing_inference
    monkeypatch.setattr(engine, "run_lap", run.call)
    monkeypatch.setattr(simulator, "RaceReplayEngine", TwoLapReplay)
    monkeypatch.setattr(simulator, "_resolve_race_dir", lambda *_: tmp_path)
    monkeypatch.setattr(simulator, "validate_radio_paths", lambda *_: None)
    monkeypatch.setattr(simulator, "_load_laps_df", lambda *_: pd.DataFrame())
    monkeypatch.setattr(simulator, "_build_rcm_feed", lambda *_: (None, None))
    monkeypatch.setattr(simulator, "_rcm_events_for_lap", lambda *_: [])
    monkeypatch.setattr(simulator, "_local_build_race_state", lambda *_, **_kw: object())

    config = simulator.SimConfig(2025, "Melbourne", "NOR", "McLaren", provider=run.provider)
    with plan_scope(run.selected):
        events = list(simulator.simulate_race(config))

    assert run.attempted == run.expected_laps
    assert events[0]["type"] == "start"
    assert events[-1]["type"] == "summary"
    assert all(event["type"] == "error" for event in events[1:-1])
    assert [event["data"]["lap"] for event in events[1:-1]] == run.expected_laps
    assert events[-1]["data"]["status"] == {"ok_laps": 0, "error_laps": len(run.expected_laps)}


def test_arcade_stops_after_terminal_plan_failure(monkeypatch, tmp_path, failing_inference):
    from src.arcade import strategy, strategy_pipeline

    run = failing_inference
    # Arcade imports the replay engine inside SimConnector.run().
    monkeypatch.setattr(replay_engine, "RaceReplayEngine", TwoLapReplay)
    featured = tmp_path / "featured.parquet"
    featured.touch()
    monkeypatch.setattr(strategy.strategy_setup, "featured_path", lambda *_: featured)
    monkeypatch.setattr(strategy.strategy_setup, "resolve_race_dir", lambda *_: tmp_path)
    monkeypatch.setattr(strategy.strategy_setup, "prepare_laps", lambda *_, **_kw: pd.DataFrame())
    monkeypatch.setattr(strategy.strategy_setup, "load_radio_corpus", lambda *_: None)
    monkeypatch.setattr(strategy.strategy_context, "race_state_for_lap", lambda *_: object())
    monkeypatch.setattr(strategy_pipeline, "run_strategy_pipeline", run.call)

    request = strategy.SimulateRequestDTO(
        2025, "Melbourne", "NOR", "McLaren", provider=run.provider
    )
    state = strategy.StrategyState()
    connector = strategy.SimConnector(request, state, plan_selection=run.selected)
    connector.run()

    assert run.attempted == run.expected_laps
    assert state.finished
    assert state.error is not None
    assert state.error.startswith(f"lap {run.expected_laps[-1]}:")
