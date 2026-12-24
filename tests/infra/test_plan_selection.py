"""Exercise plan selection and guarded catalog discovery with local fixtures."""

from __future__ import annotations

import socket
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, asdict

import httpx
import pytest

from src.f1_strat_manager.chatgpt_auth import ChatGPTAuthError
from src.f1_strat_manager.chatgpt_credentials import (
    Credential,
    CredentialStore,
    Tokens,
    connection_id_for,
)
from src.f1_strat_manager.chatgpt_responses import ChatGPTResponsesError, VisibleModel
from src.f1_strat_manager.plan_selection import (
    PlanSelection,
    PlanSelectionError,
    list_plan_models,
    plan_scope,
    require_plan_selection,
)
from src.f1_strat_manager.provider import ProviderError, resolve_launch_provider, resolve_provider

_ISSUER = "https://auth.openai.com"
_CLIENT_ID = "oaiapp_fixture"
_CONNECTION_ID = connection_id_for(_ISSUER, _CLIENT_ID)
_MODEL = "gpt-fixture.1"
_TOKEN = "fixture-plan-token"
_DECOY_KEY = "fixture-unused-api-key"


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected browser or network access in plan selection tests")

    monkeypatch.setattr(webbrowser, "open", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", _DECOY_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api-key-route.invalid/v1")
    for name in ("F1_LLM_PROVIDER", "F1_CHATGPT_CONNECTION_ID", "F1_CHATGPT_MODEL"):
        monkeypatch.delenv(name, raising=False)


def _save_grant(*, authorized: bool = True, expired: bool = False) -> None:
    store = CredentialStore()
    scopes = ("chatgpt.tokens.use.direct",) if authorized else ("openid",)
    expires_at = time.time() + (-300 if expired else 300)
    tokens = Tokens(_TOKEN, None, "fixture-id-token", "fixture-nonce", expires_at, scopes)
    credential = Credential(_ISSUER, _CLIENT_ID, "fixture-subject", store.host_id(), tokens)
    with store.locked(_CONNECTION_ID):
        store.write(_CONNECTION_ID, credential)


def test_disabled_and_explicit_provider_precedence(monkeypatch, tmp_path):
    monkeypatch.setenv("F1_LLM_PROVIDER", "chatgpt")
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "invalid")

    assert resolve_launch_provider("invalid", no_llm=True) is None
    assert resolve_provider("chatgpt", no_llm=True) is None
    assert resolve_launch_provider("openai") == "openai"
    assert resolve_launch_provider() == "chatgpt"
    with pytest.raises(ProviderError):
        resolve_provider()

    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    assert resolve_launch_provider("chatgpt") == "chatgpt"
    assert resolve_provider() == "lmstudio"
    with pytest.raises(ProviderError):
        resolve_provider("chatgpt")

    monkeypatch.delenv("F1_LLM_PROVIDER")
    with pytest.raises(ProviderError):
        resolve_launch_provider()
    assert not (tmp_path / "F1StratLab").exists()


@pytest.mark.parametrize("missing", ["F1_CHATGPT_CONNECTION_ID", "F1_CHATGPT_MODEL"])
def test_missing_selection_fails_closed(monkeypatch, missing):
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", _CONNECTION_ID)
    monkeypatch.setenv("F1_CHATGPT_MODEL", _MODEL)
    monkeypatch.delenv(missing)

    with pytest.raises(PlanSelectionError, match=missing):
        require_plan_selection()


@pytest.mark.parametrize("connection_id", ["a" * 63, "A" * 64, "../private", "a" * 64 + "\n"])
def test_invalid_connection_rejected_before_credentials(connection_id, tmp_path):
    with pytest.raises(PlanSelectionError, match="F1_CHATGPT_CONNECTION_ID"):
        PlanSelection(connection_id, _MODEL)
    with pytest.raises(PlanSelectionError, match="F1_CHATGPT_CONNECTION_ID"):
        list_plan_models(connection_id)
    assert not (tmp_path / "F1StratLab").exists()


@pytest.mark.parametrize("model", ["", " gpt-fixture", "gpt-fixture\n", "path/model", "a" * 129])
def test_invalid_model_slug(model):
    with pytest.raises(PlanSelectionError, match="F1_CHATGPT_MODEL"):
        PlanSelection(_CONNECTION_ID, model)


def test_scope_is_immutable_and_restored_after_worker_and_nested_calls(monkeypatch, tmp_path):
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", _CONNECTION_ID)
    monkeypatch.setenv("F1_CHATGPT_MODEL", _MODEL)
    worker = PlanSelection(_CONNECTION_ID, _MODEL)
    outer = PlanSelection("a" * 64, "outer-model")
    inner = PlanSelection("b" * 64, "inner-model")

    assert asdict(worker) == {
        "connection_id": _CONNECTION_ID,
        "model": _MODEL,
        "effort": None,
        "orchestrator_model": None,
        "orchestrator_effort": None,
    }
    with pytest.raises(FrozenInstanceError):
        setattr(worker, "model", "other-model")
    with plan_scope(outer):
        assert require_plan_selection() is outer
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(require_plan_selection).result() == worker
        with pytest.raises(RuntimeError, match="fixture interruption"):
            with plan_scope(inner):
                assert require_plan_selection() is inner
                raise RuntimeError("fixture interruption")
        assert require_plan_selection() is outer
    assert require_plan_selection() == worker
    assert not (tmp_path / "F1StratLab").exists()


def test_setup_shares_role_choices_without_changing_provider(monkeypatch):
    from scripts import chatgpt_account

    _save_grant()
    monkeypatch.setattr("sys.argv", ["f1-chatgpt"])
    answers = iter(["1", "1", "low", "y", "2", "high"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(
        chatgpt_account,
        "list_plan_models",
        lambda _: [
            VisibleModel("specialist", "Specialist", ("low",)),
            VisibleModel("lead", "Lead", ("high",)),
        ],
    )
    chatgpt_account.main()
    assert require_plan_selection() == PlanSelection(
        _CONNECTION_ID, "specialist", "low", "lead", "high"
    )
    with pytest.raises(ProviderError):
        resolve_launch_provider()


@pytest.mark.parametrize("grant", ["unknown", "denied", "expired"])
def test_catalog_stops_on_stale_or_denied_grant(grant):
    if grant != "unknown":
        _save_grant(authorized=grant != "denied", expired=grant == "expired")

    with pytest.raises(ChatGPTAuthError):
        list_plan_models(_CONNECTION_ID)


def _catalog_model(slug, visibility="list"):
    return {"slug": slug, "display_name": slug, "visibility": visibility}


def _mock_catalog(monkeypatch, *replies):
    requests = []
    responses = iter(replies)

    def send(_transport, request):
        assert (request.method, str(request.url)) == ("GET", "https://api.openai.com/v1/models")
        assert request.headers["Authorization"] == f"Bearer {_TOKEN}"
        assert _DECOY_KEY not in str(request.headers)
        assert request.content == b""
        requests.append(request)
        return next(responses)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)
    return requests


def test_catalog_reads_the_requested_account_each_time(monkeypatch):
    _save_grant()
    requests = _mock_catalog(
        monkeypatch,
        httpx.Response(200, json={"models": [_catalog_model(_MODEL)]}),
        httpx.Response(200, json={"models": [_catalog_model(_MODEL, "hidden")]}),
    )

    with plan_scope(PlanSelection("a" * 64, "other-account-model")):
        assert list_plan_models(_CONNECTION_ID) == [VisibleModel(_MODEL, _MODEL)]
        assert list_plan_models(_CONNECTION_ID) == []
    assert len(requests) == 2


@pytest.mark.parametrize(
    "status,payload",
    [
        (403, {"error": {"code": "chatpass_v2_scope_not_authorized"}}),
        (200, {"models": None}),
        (200, {"models": [_catalog_model("path/model")]}),
    ],
)
def test_catalog_surfaces_denied_and_invalid_replies(monkeypatch, status, payload):
    _save_grant()
    requests = _mock_catalog(monkeypatch, httpx.Response(status, json=payload))

    with pytest.raises(ChatGPTResponsesError):
        list_plan_models(_CONNECTION_ID)
    assert len(requests) == 1
