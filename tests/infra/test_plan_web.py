"""Native web host selection and origin checks with a local synthetic account."""

import json
import sys
from dataclasses import asdict, replace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scripts import run_webapp
from src.f1_strat_manager import plan_web
from src.f1_strat_manager.chatgpt_responses import VisibleModel
from src.f1_strat_manager.plan_selection import PlanSelection, require_plan_selection


def test_native_plan_keeps_the_selected_account_and_rejects_stale_tabs(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    account = "a" * 64
    calls = []

    def catalog(key):
        calls.append(key)
        return [VisibleModel("luna", "Luna", ("low",)), VisibleModel("sol", "Sol", ("high",))]

    monkeypatch.setattr(plan_web, "list_plan_models", catalog)
    backend = FastAPI()

    @backend.post("/api/v1/chat/tool-message")
    def message():
        return asdict(require_plan_selection())

    site = plan_web.create_app(backend)
    with TestClient(site, base_url=plan_web.ORIGIN, client=("127.0.0.1", 1234)) as client:
        route = "/local/chatgpt/select"
        choice = dict(
            id=account,
            model="luna",
            effort="low",
            orchestrator_model="sol",
            orchestrator_effort="high",
        )
        assert client.post(route, json=choice).status_code == 403
        assert calls == []
        client.headers.update({"Origin": plan_web.ORIGIN, "X-StratLab": "1"})
        assert client.post(route, json={**choice, "effort": "max"}).status_code == 400
        assert client.post(route, json=choice).json() == {"selected": account}
        assert calls == [account, account]
        chat = "/api/v1/chat/tool-message"
        roles = json.dumps(["luna", "low", "sol", "high"])
        for key in ("", "b" * 64):
            headers = {"X-StratLab-Account": key, "X-StratLab-Selection": roles}
            assert client.post(chat, headers=headers).status_code == 409
        headers = {"X-StratLab-Account": account, "X-StratLab-Selection": roles}
        selected = client.post(chat, headers=headers).json()
        assert selected["connection_id"] == account
        assert selected["orchestrator_effort"] == "high"
        assert selected["effort"] == "low"


@pytest.mark.parametrize("endpoint", ["tool-message-stream", "tool-message"])
def test_native_plan_rejects_stale_roles_before_dispatch(monkeypatch, tmp_path, endpoint):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    choice = PlanSelection("a" * 64, "luna", "low", "sol", "high")
    current = replace(choice, effort="high")
    store = plan_web.CredentialStore()
    store.save_selection(asdict(current))
    invoke = Mock()
    backend = FastAPI()

    @backend.post(f"/api/v1/chat/{endpoint}")
    def message():
        # A later write must not change the selection bound to this request.
        store.save_selection(asdict(choice))
        invoke(require_plan_selection())
        return {}

    with TestClient(
        plan_web.create_app(backend), base_url=plan_web.ORIGIN, client=("127.0.0.1", 1234)
    ) as client:
        client.headers.update(
            {"Origin": plan_web.ORIGIN, "X-StratLab-Account": choice.connection_id}
        )
        chat = f"/api/v1/chat/{endpoint}"
        for roles in (
            ["luna", "low", "sol", "high"],
            ["other", "high", "sol", "high"],
            ["luna", "high", None, "high"],
            ["luna", "high", "sol", None],
        ):
            response = client.post(chat, headers={"X-StratLab-Selection": json.dumps(roles)})
            assert response.status_code == 409
        assert client.post(chat).status_code == 409
        assert client.post(chat, headers={"X-StratLab-Selection": "{"}).status_code == 409
        invoke.assert_not_called()

        headers = {"X-StratLab-Selection": '["luna","high","sol","high"]'}
        assert client.post(chat, headers=[*headers.items(), *headers.items()]).status_code == 409
        invoke.assert_not_called()
        assert client.post(chat, headers=headers).status_code == 200
        invoke.assert_called_once_with(current)


def test_native_launcher_drops_chat_role_overrides(monkeypatch, tmp_path):
    (tmp_path / "docker-compose.yml").touch()
    telemetry = tmp_path / "src/telemetry"
    for path in (".venv/Scripts/python.exe", ".venv/bin/python", "webapp/dist/index.html"):
        artifact = telemetry / path
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.touch()

    monkeypatch.setattr(run_webapp, "__file__", str(tmp_path / "scripts/run_webapp.py"))
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "--provider", "chatgpt"])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("F1_CHATGPT_CHAT_MODEL", "synthetic-override")
    monkeypatch.setenv("F1_CHATGPT_CHAT_EFFORT", "high")
    launch = Mock(return_value=0)
    monkeypatch.setattr(run_webapp.subprocess, "call", launch)

    assert run_webapp.main() == 0
    env = launch.call_args.kwargs["env"]
    assert env["F1_CHATGPT_LOCAL"] == "1"
    assert env.get("F1_CHATGPT_CHAT_MODEL") is None
    assert env.get("F1_CHATGPT_CHAT_EFFORT") is None
