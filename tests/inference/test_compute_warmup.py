"""Exercise the strategy startup entry point with no provider network access."""

import json
import sys
from functools import lru_cache
from types import ModuleType, SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from src.strategy import startup


def _chat_completion(*choices):
    return {
        "id": "chatcmpl-warmup",
        "object": "chat.completion",
        "created": 0,
        "model": "warmup-n31",
        "choices": list(choices),
        "usage": {"prompt_tokens": 9, "completion_tokens": 1, "total_tokens": 10},
    }


def _choice(content="OK", *, finish_reason="stop", refusal=None):
    return {
        "index": 0,
        "finish_reason": finish_reason,
        "logprobs": None,
        "message": {"role": "assistant", "content": content, "refusal": refusal},
    }


@pytest.fixture
def local_models(monkeypatch):
    from src.strategy.inference import direct_conditional, direct_models

    loaded = []
    pace = ModuleType("src.agents.pace_agent")
    pace._get_default_pace_agent = lambda: loaded.append("pace")
    monkeypatch.setitem(sys.modules, pace.__name__, pace)
    monkeypatch.setattr(direct_models, "_tire_agent", lambda: loaded.append("tire"))
    monkeypatch.setattr(direct_models, "_situation_agent", lambda: loaded.append("situation"))
    monkeypatch.setattr(direct_conditional, "_pit_agent", lambda: loaded.append("pit"))
    return loaded


@pytest.mark.parametrize("profile,compute", [("rich", False), ("fast", False), ("no-llm", True)])
def test_local_startup_does_not_read_provider_or_compute_opt_in(
    profile, compute, local_models, monkeypatch
):
    import langchain_openai

    from src.rag import retriever

    def forbid(*args, **kwargs):
        pytest.fail("Local startup must not access the provider or retriever")

    monkeypatch.setenv("F1_STRAT_COMPUTE_WARMUP", "1")
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(langchain_openai, "ChatOpenAI", forbid)
    monkeypatch.setattr(retriever, "get_retriever", forbid)
    monkeypatch.setattr(httpx.Client, "send", forbid)

    if profile == "rich":
        startup.prewarm_models(profile, warm_nlp=False)
    else:
        startup.prewarm_models(profile, warm_nlp=False, compute=compute)

    if profile == "no-llm":
        assert local_models == ["pace"]
    else:
        assert local_models == ["pace", "tire", "situation", "pit"]


@pytest.fixture
def online_clients(monkeypatch):
    import langchain_openai

    from src.rag import retriever
    from src.strategy.inference import direct_conditional, direct_models

    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    monkeypatch.setenv("F1_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-warmup-token")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://warmup.invalid/v1")
    steps = []
    orchestrator = ModuleType("src.agents.strategy_orchestrator")
    orchestrator.CFG = SimpleNamespace(model_name="warmup-n31", base_url=None)
    orchestrator._get_orchestrator_llm = lambda: steps.append("warmup-n31")
    monkeypatch.setitem(sys.modules, orchestrator.__name__, orchestrator)

    class RadioSynthesis(BaseModel):
        summary: str

    radio = ModuleType("src.agents.radio_agent")
    radio.CFG = SimpleNamespace(model_name="warmup-radio")
    radio.RadioSynthesis = RadioSynthesis
    monkeypatch.setitem(sys.modules, radio.__name__, radio)

    for module, name in [
        (direct_models, "_build_explainer"),
        (direct_conditional, "_build_client"),
    ]:
        original = getattr(module, name)
        monkeypatch.setattr(
            module,
            name,
            lru_cache(maxsize=original.cache_parameters()["maxsize"])(original.__wrapped__),
        )

    real_client = langchain_openai.ChatOpenAI

    def build_client(**kwargs):
        client = real_client(**kwargs)
        steps.append(client.model_name)
        return client

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", build_client)
    monkeypatch.setattr(
        retriever,
        "get_retriever",
        lambda: SimpleNamespace(health_check=lambda: steps.append("retriever")),
    )
    return steps


@pytest.mark.parametrize(
    "profile,provider,client_count", [("rich", "openai", 5), ("fast", "lmstudio", 1)]
)
def test_extended_warmup_prepares_profile_and_sends_one_bounded_ping(
    profile, provider, client_count, local_models, online_clients, monkeypatch
):
    monkeypatch.setenv("F1_LLM_PROVIDER", provider)
    monkeypatch.setenv("LM_STUDIO_HOST", "lmstudio.invalid")
    monkeypatch.setenv("OPENAI_API_BASE", "https://openai-compatible.invalid/v1")
    monkeypatch.setenv("OPENAI_PROXY", "http://proxy.invalid:8080")
    requests = []
    proxies = {}
    original_init = httpx.Client.__init__

    def observe_proxy(self, *args, **kwargs):
        proxies[self] = kwargs.get("proxy")
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", observe_proxy)

    def send(self, request, **kwargs):
        assert proxies[self] == "http://proxy.invalid:8080"
        requests.append(request)
        assert online_clients[-1] == "retriever"
        return httpx.Response(200, request=request, json=_chat_completion(_choice()))

    monkeypatch.setattr(httpx.Client, "send", send)
    startup.prewarm_models(profile, warm_nlp=False, compute=True)

    assert local_models == ["pace", "tire", "situation", "pit"]
    assert len(online_clients) == client_count + 1
    assert online_clients[0] == "warmup-n31"
    (request,) = requests
    assert request.method == "POST"
    assert request.url.path == "/v1/chat/completions"
    token_limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
    hostname = "openai-compatible.invalid" if provider == "openai" else "lmstudio.invalid"
    assert request.url.host == hostname
    assert json.loads(request.content) == {
        "model": "warmup-n31",
        "messages": [{"role": "user", "content": "Reply OK."}],
        token_limit: 16,
    }
    assert request.extensions["timeout"] == dict.fromkeys(("connect", "read", "write", "pool"), 5)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"error": {"message": "fake-response-secret"}}, id="error-object"),
        pytest.param(
            {**_chat_completion(_choice()), "error": {"message": "fake-response-secret"}},
            id="error-with-choice",
        ),
        pytest.param({}, id="empty-object"),
        pytest.param(_chat_completion(), id="empty-choices"),
        pytest.param(_chat_completion({}), id="malformed-choice"),
        pytest.param(_chat_completion(_choice(None)), id="no-text"),
        pytest.param(_chat_completion(_choice(" \n")), id="whitespace-text"),
        pytest.param(_chat_completion(_choice("O", finish_reason="length")), id="truncated"),
        pytest.param(_chat_completion(_choice(refusal="fake-response-secret")), id="refusal"),
    ],
)
def test_http_200_with_unusable_completion_fails_warmup(
    payload, local_models, online_clients, monkeypatch, caplog
):
    from src.strategy.inference.warmup import ComputeWarmupError

    requests = []

    def send(self, request, **kwargs):
        requests.append(request)
        return httpx.Response(200, request=request, json=payload)

    monkeypatch.setattr(httpx.Client, "send", send)
    with pytest.raises(ComputeWarmupError, match="provider ping") as error:
        startup.prewarm_models("fast", warm_nlp=False, compute=True)

    assert len(requests) == 1
    assert error.value.__context__ is None
    assert "Check provider availability" in caplog.text
    assert "fake-response-secret" not in str(error.value)
    assert "fake-response-secret" not in caplog.text


def test_provider_timeout_is_not_retried_and_is_safe_to_display(
    local_models, online_clients, monkeypatch, caplog
):
    from src.strategy.inference.warmup import ComputeWarmupError

    sensitive_details = "https://name:password@warmup.invalid fake-warmup-token"
    requests = []

    def send(self, request, **kwargs):
        requests.append(request)
        raise httpx.ReadTimeout(sensitive_details, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    with pytest.raises(ComputeWarmupError, match="provider ping") as error:
        startup.prewarm_models("fast", warm_nlp=False, compute=True)

    assert len(requests) == 1
    assert error.value.__context__ is None
    assert "Check provider availability" in caplog.text
    for secret in sensitive_details.split():
        assert secret not in str(error.value)
        assert secret not in caplog.text


def test_retriever_failure_prevents_provider_ping(local_models, online_clients, monkeypatch):
    from src.rag import retriever
    from src.strategy.inference.warmup import ComputeWarmupError

    def locked():
        raise RuntimeError("Store busy")

    def forbid(*args, **kwargs):
        pytest.fail("Provider ping should not run when local preparation fails")

    monkeypatch.setattr(retriever, "get_retriever", locked)
    monkeypatch.setattr(httpx.Client, "send", forbid)
    with pytest.raises(ComputeWarmupError, match="RAG retriever setup.*storage lock"):
        startup.prewarm_models("rich", warm_nlp=False, compute=True)


def test_data_offline_mode_blocks_explicit_online_warmup(local_models, online_clients, monkeypatch):
    from src.strategy.inference.warmup import ComputeWarmupError

    def forbid(*args, **kwargs):
        pytest.fail("Offline startup should not connect to a provider")

    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setattr(httpx.Client, "send", forbid)
    with pytest.raises(ComputeWarmupError, match="requires online mode"):
        startup.prewarm_models("rich", warm_nlp=False, compute=True)
    assert online_clients == []
