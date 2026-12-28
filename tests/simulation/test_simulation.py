"""Exercise the no-LLM simulator, SSE endpoint, request validation and tyre chart."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from tests.conftest import skip_no_tire_models as _skip_no_models

ROOT = Path(__file__).parent.parent.parent

# Guard: simulation service needs laps_featured_YYYY.parquet + raw race dir.
_PARQUET = ROOT / "data" / "processed" / "laps_featured_2025.parquet"
_RACE_DIR = ROOT / "data" / "raw" / "2025" / "Melbourne"
_HAS_DATA = _PARQUET.exists() and _RACE_DIR.exists()
_skip_no_data = pytest.mark.skipif(
    not _HAS_DATA,
    reason="Melbourne 2025 parquet + race dir required for simulation tests",
)

# Guard: the telemetry backend must be importable — the simulation service
# lives inside ``src/telemetry/backend`` and we need ``backend.*`` on sys.path
# to import it without starting the full FastAPI app.
_BACKEND_ROOT = ROOT / "src" / "telemetry"
_HAS_BACKEND = (_BACKEND_ROOT / "backend").is_dir()
_skip_no_backend = pytest.mark.skipif(
    not _HAS_BACKEND,
    reason="src/telemetry/backend not present in this checkout",
)


def _ensure_backend_on_path() -> None:
    path_str = str(_BACKEND_ROOT)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


def _assert_complete_melbourne_window(events: list[dict]) -> None:
    error_events = [event for event in events if event["type"] == "error"]
    assert not error_events, f"no-LLM simulation emitted error frames: {error_events}"

    lap_numbers = [event["data"]["lap_number"] for event in events if event["type"] == "lap"]
    assert lap_numbers == [5, 6, 7]
    assert [event["type"] for event in events] == ["start", "lap", "lap", "lap", "summary"]
    assert events[-1]["data"]["status"] == {"ok_laps": 3, "error_laps": 0}


# ---------------------------------------------------------------------------
# Unit — simulate_race generator contract
# ---------------------------------------------------------------------------


@_skip_no_data
@_skip_no_backend
def test_simulate_race_emits_start_lap_summary():
    """The no-LLM generator reports each requested lap and completes the window."""
    _ensure_backend_on_path()
    from backend.services.simulation import SimConfig, simulate_race

    config = SimConfig(
        year=2025,
        gp="Melbourne",
        driver="NOR",
        team="McLaren",
        lap_range=(5, 7),
        no_llm=True,
        interval_s=0.0,
    )

    events = list(simulate_race(config))
    _assert_complete_melbourne_window(events)

    # Spot-check the LapDecision schema on the first lap payload.
    first_lap = events[1]["data"]
    assert "action" in first_lap
    assert "scenario_scores" in first_lap
    assert isinstance(first_lap["scenario_scores"], dict)

    # The memory fields must be on the wire even on this branch, so the webapp can
    # rely on their presence rather than probing for them. no-llm builds no prompt,
    # so there is no block: the values are the explicit "no memory here" pair, not
    # missing keys.
    assert "memory_block" in first_lap, (
        "LapDecision must always carry memory_block; the webapp reads it to explain "
        "a changed recommendation and cannot branch on a key that sometimes exists"
    )
    assert first_lap["memory_block"] is None, "the no-llm branch builds no prompt to hold a block"
    assert first_lap["plan_changed"] is False


# ---------------------------------------------------------------------------
# Integration — /api/v1/strategy/simulate SSE endpoint
# ---------------------------------------------------------------------------


@_skip_no_data
@_skip_no_backend
def test_simulate_endpoint_streams_sse_frames(monkeypatch):
    """The endpoint sends the complete no-LLM lap window as SSE data frames."""
    _ensure_backend_on_path()
    from backend.api.v1.endpoints import strategy
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    app = FastAPI()
    app.include_router(strategy.router, prefix="/api/v1")

    payload = {
        "year": 2025,
        "gp": "Melbourne",
        "driver": "NOR",
        "team": "McLaren",
        "lap_range": [5, 7],
        "no_llm": True,
        "provider": "lmstudio",
        "interval_s": 0.0,
    }

    with TestClient(app) as client:
        with client.stream("POST", "/api/v1/strategy/simulate", json=payload) as response:
            assert response.status_code == 200, response.read()
            assert "text/event-stream" in response.headers.get("content-type", "")

            events = [
                json.loads(line[len("data:") :])
                for line in response.iter_lines()
                if line.startswith("data:")
            ]

    _assert_complete_melbourne_window(events)
    assert events[0]["data"]["provider"] is None
    assert os.environ["F1_LLM_PROVIDER"] == "lmstudio"


# ---------------------------------------------------------------------------
# Unit — SimulateRequest Pydantic validation
# ---------------------------------------------------------------------------


@_skip_no_backend
def test_simulate_request_schema_defaults():
    _ensure_backend_on_path()
    from backend.api.v1.endpoints.strategy import SimulateRequest

    req = SimulateRequest(year=2025, gp="Melbourne", driver="NOR", team="McLaren")
    assert req.no_llm is False
    assert req.provider is None
    assert req.risk_tolerance == 0.5
    assert req.interval_s == 0.0
    assert req.lap_range is None

    explicit = SimulateRequest(
        year=2025, gp="Melbourne", driver="NOR", team="McLaren", provider="openai"
    )
    assert explicit.provider == "openai"


@_skip_no_backend
def test_simulate_request_rejects_invalid_provider():
    _ensure_backend_on_path()
    from backend.api.v1.endpoints.strategy import SimulateRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SimulateRequest(
            year=2025, gp="Melbourne", driver="NOR", team="McLaren", provider="anthropic"
        )


@_skip_no_backend
@_skip_no_models
def test_the_memory_block_reaches_the_lap_payload():
    _ensure_backend_on_path()
    from types import SimpleNamespace

    from backend.services.simulation.simulator import _parse_lap_decision

    block = "DECISION MEMORY (your own previous calls this race):\n  Last call: STAY_OUT.\n"
    race_state = SimpleNamespace(
        lap=42, compound="MEDIUM", tyre_life=20, position=3, gap_ahead_s=1.8
    )
    result = SimpleNamespace(
        action="PIT_NOW",
        confidence=0.9,
        reasoning="stub",
        scenario_scores={},
        pace_mode=None,
        risk_posture=None,
        pit_lap_target=42,
        compound_next="HARD",
        undercut_target=None,
    )

    decision = _parse_lap_decision(
        result, race_state, {}, 90.0, memory_block=block, plan_changed=True
    )
    payload = decision.model_dump()

    assert payload["memory_block"] == block
    assert payload["plan_changed"] is True


@_skip_no_backend
def test_tire_range_uses_the_current_raw_compound_for_stint_selection(
    monkeypatch, plan_agent_artifacts
):
    _ensure_backend_on_path()
    from types import SimpleNamespace

    import pandas as pd
    from backend.api.v1.endpoints import strategy
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    from src.agents import tire_agent

    laps = pd.DataFrame(
        {
            "GP_Name": ["Barcelona"] * 6,
            "Driver": ["HAM"] * 6,
            "LapNumber": [18, 19, 20, 21, 22, 23],
            "Compound": ["MEDIUM"] * 4 + [None, "SOFT"],
            "TyreLife": [1, 2, 3, 4, 5, 1],
            "Stint": [2, 2, 2, 2, None, 3],
            "LapTime_s": [90.0] * 6,
            "Team": ["Mercedes"] * 6,
        }
    )
    selected_laps = []

    class Agent(tire_agent.TireAgent):
        def _build_stint_tensor(self, stint, compound_id, _session_meta):
            selected_laps.append((compound_id, stint["LapNumber"].tolist()))
            return object()

    class Model:
        def eval(self):
            return self

        def __call__(self, _tensor):
            return SimpleNamespace(item=lambda: 0.123)

    bundles = {compound: {"model": Model()} for compound in ("C2", "C3")}
    cfg = SimpleNamespace(
        cluster_for=lambda _gp, _default: 0, team_id_map={}, load_all_bundles=lambda: bundles
    )
    agent = Agent(cfg, preserve_rng=True)

    monkeypatch.setattr(strategy, "get_laps_df", lambda _year: laps)
    monkeypatch.setattr(tire_agent, "_get_default_tire_agent", lambda: agent)
    compound_ids = {"MEDIUM": "C2", "SOFT": "C3"}
    monkeypatch.setattr(tire_agent, "_compound_name_to_id", lambda name, *_: compound_ids.get(name))

    app = FastAPI()
    app.include_router(strategy.router, prefix="/api/v1")
    app.dependency_overrides[strategy._require_laps_df] = lambda year=2025: laps
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/strategy/tire-range",
            json={"year": 2024, "gp": "Barcelona", "driver": "HAM", "lap_start": 20, "lap_end": 23},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    predictions = {prediction["lap"]: prediction["pred"] for prediction in result["predictions"]}
    assert predictions[20] == pytest.approx(0.123)
    assert predictions[21] == pytest.approx(0.123)
    assert predictions[22] is None
    assert predictions[23] == pytest.approx(0.123)
    assert selected_laps == [("C2", [18, 19, 20]), ("C2", [18, 19, 20, 21]), ("C3", [23])]
