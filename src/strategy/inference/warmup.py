"""Explicit preparation of the rich and fast replay inference paths."""

from __future__ import annotations

import logging
import os
from typing import Literal

logger = logging.getLogger(__name__)

_PING_TIMEOUT = 5.0
_PING_TOKENS = 16


class ComputeWarmupError(RuntimeError):
    """A compute warmup step failed with a message safe to display to the user."""


def prepare_local_specialists() -> None:
    """Prepare the same cached models used by direct specialists during replay."""
    from . import direct_conditional, direct_models

    with direct_models._TIRE_LOCK:
        direct_models._tire_agent()
    with direct_models._SITUATION_LOCK:
        direct_models._situation_agent()
    with direct_conditional._PIT_LOCK:
        direct_conditional._pit_agent()


def prepare_compute(profile: Literal["rich", "fast"]) -> None:
    """Prepare inference resources, probing only the legacy providers."""
    if os.getenv("F1_STRAT_OFFLINE") == "1":
        message = (
            "Strategy compute warmup requires online mode. Disable compute warmup for offline runs."
        )
        logger.warning("%s", message)
        raise ComputeWarmupError(message)

    failure = "N31 client setup. Check the selected provider and its credentials."
    try:
        from src.agents.strategy_orchestrator import _get_orchestrator_llm
        from src.f1_strat_manager.provider import resolve_launch_provider

        provider = resolve_launch_provider()
        if provider == "chatgpt":
            failure = "N31 client setup. Select a ChatGPT connection and model."

        _get_orchestrator_llm()

        failure = "direct specialist setup. Check strategy model files and provider configuration."
        from . import direct_conditional, direct_models

        if profile == "rich" and provider != "chatgpt":
            direct_models.prepare_clients()
            direct_conditional.prepare_clients()
        else:
            prepare_local_specialists()

        if provider == "chatgpt":
            return

        failure = (
            "RAG retriever setup. Check the local FIA index, its storage lock and embedding model."
        )
        from src.rag.retriever import get_retriever

        with direct_conditional._RAG_LOCK:
            get_retriever().health_check()

        failure = "provider ping. Check provider availability, credentials and the N31 model."
        _ping_provider(provider)
    except Exception:
        # Provider errors can carry credentials, request bodies or endpoint URLs.
        # Raise outside the handler so those details never reach the caller.
        message = f"Strategy compute warmup failed during {failure}"
        logger.warning("%s", message)
    else:
        return
    raise ComputeWarmupError(message)


def _ping_provider(provider: str | None) -> None:
    import httpx
    from openai import OpenAI
    from openai.types.chat import ChatCompletion

    from src.agents._shared_defaults import lm_studio_base_url, orchestrator_model
    from src.agents.strategy_orchestrator import CFG

    # Keep the probe's timeout and retries independent of the inference client.
    if provider == "lmstudio":
        base_url = CFG.base_url or lm_studio_base_url()
        api_key = "lm-studio"
        token_limit = {"max_tokens": _PING_TOKENS}
    else:
        base_url = os.getenv("OPENAI_API_BASE") or None
        api_key = None
        token_limit = {"max_completion_tokens": _PING_TOKENS}

    with (
        httpx.Client(follow_redirects=False, proxy=os.getenv("OPENAI_PROXY") or None) as transport,
        OpenAI(
            base_url=base_url,
            api_key=api_key,
            organization=os.getenv("OPENAI_ORG_ID") or os.getenv("OPENAI_ORGANIZATION"),
            timeout=_PING_TIMEOUT,
            max_retries=0,
            http_client=transport,
        ) as client,
    ):
        response = client.chat.completions.with_raw_response.create(
            model=CFG.model_name or orchestrator_model(),
            messages=[{"role": "user", "content": "Reply OK."}],
            **token_limit,
        )
        payload = response.http_response.json()

    if not isinstance(payload, dict) or payload.get("error") is not None:
        raise ValueError("Provider ping did not return a chat completion.")
    completion = ChatCompletion.model_validate(payload, strict=True)
    if not completion.choices:
        raise ValueError("Provider ping did not return a completion choice.")

    choice = completion.choices[0]
    if (
        choice.finish_reason != "stop"
        or choice.message.refusal
        or choice.message.tool_calls
        or not (choice.message.content or "").strip()
    ):
        raise ValueError("Provider ping did not return usable assistant text.")
