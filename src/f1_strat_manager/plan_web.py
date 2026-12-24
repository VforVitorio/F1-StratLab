"""Serve Telemetry and local ChatGPT account controls on one loopback origin."""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.routing import Mount

from .chatgpt_auth import ChatGPTAuthError
from .chatgpt_credentials import CredentialError, CredentialStore
from .chatgpt_host import _CONSENT, _CSP, _DIST, _STATUS, _account_request, _valid_id
from .chatgpt_responses import ChatGPTResponsesError
from .plan_selection import PlanSelection, PlanSelectionError, list_plan_models, plan_scope

HOST = "127.0.0.1:5188"
ORIGIN = f"http://{HOST}"


def _account(action: str, data: dict) -> tuple[int, dict]:
    """Keep the browser contract limited to account references and model preferences."""
    store = CredentialStore()
    if action == "status" and not data:
        code, result = _account_request(_STATUS, None)
        if code == 200 and (saved := store.selection()):
            selected = PlanSelection(**saved)
            if any(
                a["authorized"] and a["id"] == selected.connection_id for a in result["accounts"]
            ):
                result["selection"] = asdict(selected)
        return code, result
    key = data.get("id")
    if action == "consent" and data.keys() == {"id"} and (key is None or _valid_id(key)):
        return _account_request(_CONSENT, key)
    if _valid_id(key):
        if action == "models" and data.keys() == {"id"}:
            return 200, {"models": [asdict(m) for m in list_plan_models(key)]}
        if action == "select" and data.keys() == {
            "id",
            "model",
            "effort",
            "orchestrator_model",
            "orchestrator_effort",
        }:
            choice = PlanSelection(
                key,
                data["model"],
                data["effort"],
                data["orchestrator_model"],
                data["orchestrator_effort"],
            )
            available = {m.slug: m for m in list_plan_models(key)}
            for role in (choice, choice.for_orchestrator()):
                model = available.get(role.model)
                if not model or (role.effort and role.effort not in model.efforts):
                    return 400, {"error": "Select an available model and reasoning level."}
            store.save_selection(asdict(choice))
            return 200, {"selected": key}
    return 400, {"error": "Invalid account request."}


def create_app(backend: FastAPI) -> FastAPI:
    """Keep the existing Telemetry API and lifespan behind same-origin checks."""
    consent = asyncio.Lock()
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @site.post("/local/chatgpt/{action}")
    async def account(action: str, request: Request):
        if (
            request.headers.getlist("x-stratlab") != ["1"]
            or request.headers.getlist("content-type") != ["application/json"]
            or not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > 2048
        ):
            return JSONResponse({}, status_code=400)
        try:
            data = await request.json()
            if not isinstance(data, dict):
                return JSONResponse({}, status_code=400)
            if action == "consent":
                if consent.locked():
                    return JSONResponse({}, status_code=409)
                async with consent:
                    code, result = await run_in_threadpool(_account, action, data)
            else:
                code, result = await run_in_threadpool(_account, action, data)
            return JSONResponse(result, status_code=code)
        except (ValueError, RecursionError, PlanSelectionError):
            return JSONResponse({}, status_code=400)
        except (CredentialError, ChatGPTAuthError, ChatGPTResponsesError, OSError):
            return JSONResponse({"error": "ChatGPT account unavailable."}, status_code=409)

    site.mount("/assets", StaticFiles(directory=_DIST / "assets", check_dir=False))

    @site.get("/{path:path}")
    async def page(path: str):
        return FileResponse(
            _DIST / (path if path in {"apple-touch-icon.png", "favicon.png"} else "index.html")
        )

    @site.middleware("http")
    async def local_only(request: Request, call_next):
        headers = request.headers
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or headers.getlist("host") != [HOST]
            or (request.method != "GET" and headers.getlist("origin") != [ORIGIN])
            or (headers.get("sec-fetch-site") not in (None, "same-origin", "none"))
        ):
            return JSONResponse({}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # Keep the application routes ahead of the SPA fallback.
    site.router.lifespan_context = lambda _: backend.router.lifespan_context(backend)
    site.router.routes.insert(0, _TelemetryAPI(backend))
    return site


def _matches_chat_selection(headers: Headers, selected: PlanSelection) -> bool:
    if headers.getlist("x-stratlab-account") != [selected.connection_id]:
        return False
    values = headers.getlist("x-stratlab-selection")
    if len(values) != 1:
        return False
    try:
        roles = json.loads(values[0])
    except (ValueError, RecursionError):
        return False
    return roles == [
        selected.model,
        selected.effort,
        selected.orchestrator_model,
        selected.orchestrator_effort,
    ]


class _TelemetryAPI(Mount):
    """Forward the unmodified /api/v1 path and snapshot the selection per operation."""

    def __init__(self, backend: FastAPI):
        super().__init__("/api", app=backend)

    async def handle(self, scope, receive, send):
        scope = dict(scope, root_path="")
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["method"] == "POST":
            try:
                saved = await run_in_threadpool(CredentialStore().selection)
                selected = PlanSelection(**saved) if saved else None
            except (CredentialError, PlanSelectionError):
                await JSONResponse({}, status_code=409)(scope, receive, send)
                return
            if scope["path"].startswith("/api/v1/chat/") and (
                selected is None or not _matches_chat_selection(Headers(scope=scope), selected)
            ):
                await JSONResponse({"detail": "Review your ChatGPT selection."}, status_code=409)(
                    scope, receive, send
                )
                return
            if selected:
                with plan_scope(selected):
                    await self.app(scope, receive, send)
                return
        await self.app(scope, receive, send)


def main() -> None:
    """Start only from the isolated f1-webapp subscription launcher."""
    import uvicorn
    from backend.core.config import configured_strategy_provider
    from backend.main import app

    if configured_strategy_provider() != "chatgpt" or os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Use f1-webapp --provider chatgpt.")
    print(f"F1 StratLab with ChatGPT at {ORIGIN}/chat", flush=True)
    uvicorn.run(create_app(app), host="127.0.0.1", port=5188, proxy_headers=False, access_log=False)


if __name__ == "__main__":
    main()
