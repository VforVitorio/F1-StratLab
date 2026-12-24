"""Exercise the selected model, LangChain and guarded wire together without a real account."""

import json
import socket

import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from src.f1_strat_manager.chatgpt_auth import ChatGPTAuth
from src.f1_strat_manager.plan_model import PlanChatModel, plan_model
from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope


class Decision(BaseModel, extra="forbid"):
    pit: bool


def test_plan_model_keeps_the_selected_account_through_dispatch(monkeypatch):
    from langchain_core.caches import InMemoryCache
    from langchain_core.language_models import chat_models

    cache = InMemoryCache()
    monkeypatch.setattr(chat_models, "get_llm_cache", lambda: cache)

    def offline(*args, **kwargs):
        pytest.fail("A plan request escaped the guarded mock transport")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setenv("OPENAI_API_KEY", "never-use-api-billing")
    monkeypatch.setenv("F1_LLM_PROVIDER", "chatgpt")
    monkeypatch.setattr(ChatGPTAuth, "_access_token", lambda self, key: "fixture-" + key)
    sent = []

    def dispatch(self, request):
        assert request.url.host == "api.openai.com"
        bearer = request.headers["authorization"]
        assert bearer.startswith("Bearer fixture-")
        if request.method == "GET":
            assert request.url.path == "/v1/models"
            model = {"slug": "fixture-model", "display_name": "Test", "visibility": "list"}
            return httpx.Response(200, json={"models": [model]})
        assert (request.method, request.url.path) == ("POST", "/v1/responses")
        body = json.loads(request.content)
        assert body["model"] == "fixture-model"
        assert body["store"] is False and body["stream"] is True
        assert body["instructions"] == "Choose a strategy."
        assert body["text"]["format"]["strict"] is True
        assert not {"temperature", "max_output_tokens", "previous_response_id"} & body.keys()
        sent.append(bearer)
        item = {
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [
                {
                    "type": "output_text",
                    "text": json.dumps({"pit": bearer.endswith(first.connection_id)}),
                }
            ],
        }
        event = {
            "type": "response.completed",
            "response": {"status": "completed", "output": [item]},
        }
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=f"data: {json.dumps(event)}\n\n",
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", dispatch)
    first = PlanSelection("a" * 64, "fixture-model")
    second = PlanSelection("b" * 64, "fixture-model")
    prompt = [SystemMessage(content="Choose a strategy."), HumanMessage(content="Lap 4")]
    with plan_scope(first):
        client = plan_model().with_structured_output(Decision)
        with plan_scope(second):
            other = plan_model().with_structured_output(Decision)
            assert other.invoke(prompt) == Decision(pit=False)
        assert client.invoke(prompt) == Decision(pit=True)
    expected = ["Bearer fixture-" + s.connection_id for s in (second, first)]
    assert sent == expected

    for options in ({}, {"cache": None}, {"cache": True}, {"cache": InMemoryCache()}):
        sent.clear()
        for selection in (second, first):
            direct = PlanChatModel(selection=selection, **options)
            decision = direct.with_structured_output(Decision).invoke(prompt)
            assert decision == Decision(pit=selection == first)
        assert sent == expected
