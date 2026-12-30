"""The simulation API rejects provider changes without affecting chat requests."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

ROOT = Path(__file__).resolve().parents[2]
TELEMETRY_ROOT = ROOT / "src" / "telemetry"


def test_matching_provider_is_used_during_a_concurrent_conflict(monkeypatch):
    if not (TELEMETRY_ROOT / "backend").is_dir():
        pytest.skip("src/telemetry/backend is not present in this checkout")
    monkeypatch.syspath_prepend(str(TELEMETRY_ROOT))

    from backend.api.v1.endpoints import strategy
    from backend.services.simulation import simulator
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    monkeypatch.setenv("F1_RATE_LIMIT_OFF", "1")
    monkeypatch.setattr(simulator, "_prepare_replay", lambda _config: None)
    started, release = Event(), Event()
    providers = []

    def replay(_config, provider, _replay, _stop, *, is_terminal_plan_error):
        assert is_terminal_plan_error is None
        started.set()
        assert release.wait(5), "the concurrent request did not release the matching stream"
        providers.append(os.environ.get("F1_LLM_PROVIDER"))
        yield {"type": "start", "data": {"provider": provider}}

    monkeypatch.setattr(simulator, "_simulate_race", replay)

    app = FastAPI()
    app.include_router(strategy.router, prefix="/api/v1")
    payload = {"year": 2025, "gp": "Melbourne", "driver": "NOR", "team": "McLaren"}

    def request(provider):
        with TestClient(app) as client:
            return client.post("/api/v1/strategy/simulate", json=payload | {"provider": provider})

    with ThreadPoolExecutor(max_workers=2) as pool:
        matching = pool.submit(request, "openai")
        try:
            assert started.wait(5), "the matching simulation did not start"
            conflict = pool.submit(request, "lmstudio").result(timeout=5)
            assert conflict.status_code == 409
            assert conflict.headers["content-type"] == "application/json"
        finally:
            release.set()
        response = matching.result(timeout=5)

    assert response.status_code == 200, response.text
    assert "text/event-stream" in response.headers.get("content-type", "")
    assert '"provider": "openai"' in response.text
    assert providers == ["openai"]
    assert os.environ["F1_LLM_PROVIDER"] == "openai"


def test_provider_conflict_is_rejected_while_chat_is_in_flight(monkeypatch):
    if not (TELEMETRY_ROOT / "backend").is_dir():
        pytest.skip("src/telemetry/backend is not present in this checkout")
    monkeypatch.syspath_prepend(str(TELEMETRY_ROOT))

    from backend.api.v1.endpoints import chat, strategy
    from backend.services.chatbot import llm_service
    from fastapi import FastAPI
    from starlette.testclient import TestClient

    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("F1_RATE_LIMIT_OFF", "1")
    monkeypatch.setattr(llm_service, "LLM_PROVIDER", "lmstudio")
    chat_provider = llm_service.LLM_PROVIDER
    chat_started = Event()
    finish_chat = Event()
    chat_observations: list[tuple[str | None, str]] = []

    def local_chat_stub(**_kwargs):
        chat_observations.append((os.environ.get("F1_LLM_PROVIDER"), llm_service.LLM_PROVIDER))
        chat_started.set()
        if not finish_chat.wait(timeout=10):
            raise TimeoutError("the provider isolation test did not release the chat stub")
        return {
            "choices": [{"message": {"content": "local test response"}}],
            "model": "local-test",
            "usage": {"total_tokens": 1},
        }

    monkeypatch.setattr(chat, "lm_send_message", local_chat_stub)

    app = FastAPI()
    app.include_router(strategy.router, prefix="/api/v1")
    app.include_router(chat.router, prefix="/api/v1")

    def send_chat():
        with TestClient(app) as client:
            return client.post("/api/v1/chat/message", json={"text": "status"})

    def send_conflicting_simulation():
        with TestClient(app) as client:
            return client.post(
                "/api/v1/strategy/simulate",
                json={
                    "year": 2025,
                    "gp": "Melbourne",
                    "driver": "NOR",
                    "team": "McLaren",
                    "no_llm": False,
                    "provider": "openai",
                },
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        chat_future = executor.submit(send_chat)
        try:
            assert chat_started.wait(timeout=5), "chat did not reach the local LLM boundary"
            simulation_response = executor.submit(send_conflicting_simulation).result(timeout=5)
            assert simulation_response.status_code == 409, simulation_response.text
            assert "text/event-stream" not in simulation_response.headers.get("content-type", "")
            assert os.environ["F1_LLM_PROVIDER"] == "lmstudio"
        finally:
            finish_chat.set()

        chat_response = chat_future.result(timeout=10)

    assert chat_response.status_code == 200, chat_response.text
    assert chat_response.json()["response"] == "local test response"
    assert chat_observations == [("lmstudio", chat_provider)]
    assert llm_service.LLM_PROVIDER == chat_provider
