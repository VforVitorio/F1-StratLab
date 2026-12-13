"""Install offline transport, constructor and socket probes in each Python process."""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from functools import wraps
from importlib.machinery import PathFinder
from pathlib import Path
from threading import Lock

_LOG_DIR = os.environ.get("F1_WORKER_EVIDENCE_DIR")
_LOCK = Lock()
_CONTENT = json.dumps(
    {
        "action": "STAY_OUT",
        "reasoning": "local deterministic response",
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


def _write(channel: str, **fields: object) -> None:
    if _LOG_DIR is None:
        raise RuntimeError("offline evidence log is disabled")
    event = {"pid": os.getpid(), "at_ns": time.perf_counter_ns(), **fields}
    line = (json.dumps(event, sort_keys=True) + "\n").encode()
    with _LOCK, (Path(_LOG_DIR) / f"{channel}.jsonl").open("ab", buffering=0) as stream:
        stream.write(line)


def _block(name: str, *_args, **_kwargs):
    _write("network", blocked=name)
    raise OSError("Live network access is disabled in the worker measurement")


def _watch_chat_openai(module) -> None:
    original = module.ChatOpenAI.__init__

    @wraps(original)
    def observed(instance, *args, **kwargs):
        caller = sys._getframe(1).f_globals.get("__name__", "")
        original(instance, *args, **kwargs)
        _write("constructors", owner=caller, model=instance.model_name)

    module.ChatOpenAI.__init__ = observed


class _ChatOpenAIObserver:
    """Observe the real constructor without importing the SDK before the worker needs it."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname != "langchain_openai":
            return None
        spec = PathFinder.find_spec(fullname, path, target)
        if spec is None or spec.loader is None:
            raise ImportError("ChatOpenAI constructor observer has no loader")
        original = spec.loader.exec_module

        def exec_module(module):
            original(module)
            _watch_chat_openai(module)

        spec.loader.exec_module = exec_module
        return spec


def _install() -> None:
    for owner, names in (
        (
            socket,
            (
                "getaddrinfo",
                "gethostbyname",
                "gethostbyname_ex",
                "gethostbyaddr",
                "getnameinfo",
                "create_connection",
            ),
        ),
        (
            socket.socket,
            ("connect", "connect_ex", "send", "sendall", "sendto", "sendmsg", "sendfile"),
        ),
    ):
        for name in names:
            if hasattr(owner, name):
                setattr(owner, name, lambda *a, _name=name, **kw: _block(_name, *a, **kw))

    import httpx

    def fake_response(request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.host == "api.openai.com" and url.scheme == "https" and url.port in (None, 443):
            token = "test-key"
        elif url.host == "localhost" and url.scheme == "http" and url.port == 1234:
            token = "lm-studio"
        else:
            return _block("unexpected HTTPX endpoint")
        if (
            request.method != "POST"
            or url.path != "/v1/chat/completions"
            or request.headers.get("Authorization") != f"Bearer {token}"
        ):
            return _block("unexpected HTTPX request or credentials")
        body = json.loads(request.content)
        _write("http", host=url.host, model=body.get("model"))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-worker-test",
                "object": "chat.completion",
                "created": 1710000000,
                "model": body.get("model", "worker-test"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": _CONTENT},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
            request=request,
        )

    async def fake_async_response(_transport, request):
        return fake_response(request)

    httpx.HTTPTransport.handle_request = lambda _transport, request: fake_response(request)
    httpx.AsyncHTTPTransport.handle_async_request = fake_async_response
    if "langchain_openai" in sys.modules:
        _watch_chat_openai(sys.modules["langchain_openai"])
    else:
        sys.meta_path.insert(0, _ChatOpenAIObserver())
    _write("guards", entry=Path(sys.argv[0]).name)


if _LOG_DIR is not None:
    try:
        _install()
    except Exception as error:
        # Python normally suppresses sitecustomize errors. Never continue unguarded.
        sys.stderr.write(f"Offline probe failed to initialize ({type(error).__name__})\n")
        os._exit(78)
