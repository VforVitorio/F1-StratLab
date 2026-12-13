"""Spawn a deterministic real ChatOpenAI probe for provider routing tests."""

from __future__ import annotations

import json
import os
import socket
import sys
from contextlib import ExitStack
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if __name__ in {"__main__", "__mp_main__"}:
    sys.path.insert(0, str(ROOT))


def resolve_data_root(repo: Path) -> Path:
    """Prefer the configured or checkout data, then the main worktree's data."""
    override = os.environ.get("F1_STRAT_DATA_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    local = repo / "data"
    git_file = repo / ".git"
    if not git_file.is_file() or (local / "models/tire_degradation/routing_config.json").is_file():
        return local
    prefix, _, git_dir = git_file.read_text(encoding="utf-8").partition(": ")
    if prefix != "gitdir":
        return local
    worktree_git_dir = repo / git_dir.strip()
    common_dir = worktree_git_dir / "commondir"
    if not common_dir.is_file():
        return local
    return (
        worktree_git_dir / common_dir.read_text(encoding="utf-8").strip()
    ).resolve().parent / "data"


_SYNTHESIS = json.dumps(
    {
        "action": "STAY_OUT",
        "reasoning": "deterministic provider probe",
        "confidence": 0.5,
        "pit_lap_target": None,
        "compound_next": None,
        "undercut_target": None,
        "pace_mode": "NEUTRAL",
        "target_lap_time_s": None,
        "risk_posture": "BALANCED",
        "contingencies": [],
        "key_risks": [],
        "expected_stint_end": None,
    }
)


def _request_details(request: Any, requests: list[dict[str, str]]) -> Any:
    body = json.loads(request.content)
    requests.append({"url": str(request.url), "model": str(body.get("model", ""))})
    response = {
        "id": "chatcmpl-local-probe",
        "object": "chat.completion",
        "created": 1710000000,
        "model": body.get("model", "local-probe"),
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": _SYNTHESIS},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }
    import httpx

    return httpx.Response(200, json=response, request=request)


async def _async_response(request: Any, requests: list[dict[str, str]]) -> Any:
    return _request_details(request, requests)


def _blocked(attempts: list[str], name: str, *_args: object, **_kwargs: object) -> None:
    attempts.append(name)
    raise OSError("provider probe blocked network traffic")


def _probe_child(connection: Connection, provider: str) -> None:
    import httpx

    # Keep provider configuration and credentials confined to this child.
    os.environ["OPENAI_API_KEY"] = "test-key"
    os.environ["LM_STUDIO_HOST"] = "localhost"

    requests: list[dict[str, str]] = []
    constructors: list[dict[str, str]] = []
    blocked: list[str] = []

    try:
        with ExitStack() as stack:
            for owner, names in (
                (
                    socket,
                    ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "create_connection"),
                ),
                (
                    socket.socket,
                    ("connect", "connect_ex", "send", "sendall", "sendto", "sendmsg"),
                ),
            ):
                for name in names:
                    if hasattr(owner, name):
                        stack.enter_context(
                            patch.object(
                                owner, name, lambda *a, _n=name, **k: _blocked(blocked, _n, *a, **k)
                            )
                        )

            stack.enter_context(
                patch.object(
                    httpx.HTTPTransport,
                    "handle_request",
                    lambda _self, request: _request_details(request, requests),
                )
            )
            stack.enter_context(
                patch.object(
                    httpx.AsyncHTTPTransport,
                    "handle_async_request",
                    lambda _self, request: _async_response(request, requests),
                )
            )

            from langchain_openai import ChatOpenAI

            original_init = ChatOpenAI.__init__

            def count_constructor(self, *args, **kwargs):
                original_init(self, *args, **kwargs)
                constructors.append(
                    {
                        "model": str(kwargs.get("model", "")),
                        "base_url": str(kwargs.get("base_url") or "default"),
                    }
                )

            stack.enter_context(patch.object(ChatOpenAI, "__init__", count_constructor))
            from scripts.cli.setup_run import prewarm_agents, setup_run

            with setup_run(
                no_llm=provider == "no-llm",
                provider="openai" if provider == "no-llm" else provider,
                dotenv_path=ROOT / "missing-provider-probe.env",
            ) as mode:
                if provider == "no-llm":
                    if not prewarm_agents(mode):
                        raise AssertionError("offline agent prewarm failed")
                    result = None
                else:
                    from langchain_core.messages import HumanMessage

                    from src.agents import radio_agent, rag_agent
                    from src.agents.tire_agent import _get_default_tire_agent

                    tire_agent = _get_default_tire_agent()
                    react_agent = tire_agent.get_react_agent()
                    if tire_agent.get_react_agent() is not react_agent:
                        raise AssertionError("N26 rebuilt its provider agent in one worker")
                    react_agent.invoke(
                        {"messages": [HumanMessage(content="provider routing probe")]}
                    )

                    from src.agents import strategy_orchestrator

                    model = strategy_orchestrator._get_orchestrator_llm()
                    result = [model.invoke("provider routing probe").action for _ in range(2)]
                    radio_agent._get_radio_llm()
                    rag_agent.get_rag_react_agent()
                    radio_agent._get_radio_llm()
                    rag_agent.get_rag_react_agent()

            connection.send(
                {
                    "provider": mode.provider,
                    "profile": mode.profile,
                    "pid": os.getpid(),
                    "constructors": constructors,
                    "requests": requests,
                    "blocked_network": blocked,
                    "actions": result,
                }
            )
    except BaseException as error:
        connection.send({"error_type": type(error).__name__, "blocked_network": blocked})
        raise
    finally:
        connection.close()


def main() -> None:
    providers = ("openai", "lmstudio", "no-llm")
    context = get_context("spawn")
    processes = []
    receivers = []
    for provider in providers:
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_probe_child, args=(sender, provider))
        process.start()
        sender.close()
        processes.append((provider, process))
        receivers.append((provider, receiver))

    results = {}
    for provider, receiver in receivers:
        if not receiver.poll(60):
            raise TimeoutError(f"provider child timed out: {provider}")
        results[provider] = receiver.recv()
        receiver.close()
    for provider, process in processes:
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
        if process.exitcode != 0:
            raise RuntimeError(f"provider child failed: {provider} ({process.exitcode})")

    for provider in providers:
        result = results[provider]
        if "error_type" in result:
            raise RuntimeError(f"provider child failed: {provider} {result}")
        expected = provider if provider != "no-llm" else None
        if result["provider"] != expected or result["blocked_network"]:
            raise AssertionError(f"provider isolation failed: {provider} {result}")
        if provider == "no-llm":
            if result["profile"] != "no-llm" or result["constructors"] or result["requests"]:
                raise AssertionError(f"no-LLM constructed a provider client: {result}")
        elif (
            len(result["constructors"]) != 4
            or len(result["requests"]) != 3
            or result["actions"] != ["STAY_OUT", "STAY_OUT"]
        ):
            raise AssertionError(f"unexpected real provider client behavior: {provider} {result}")
    if len({result["pid"] for result in results.values()}) != len(providers):
        raise AssertionError("provider probes did not run in isolated processes")
    print("PROVIDER_PROBE:" + json.dumps(results, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
