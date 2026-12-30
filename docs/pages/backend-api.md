# Backend API Reference (FastAPI)

## Overview

The FastAPI backend in `src/telemetry/backend/` serves the React web app, provider-backed chat, telemetry comparisons and strategy predictions. Its six REST routers use `/api/v1`.

`backend/main.py` creates the FastAPI app and registers all routers. From
`src/telemetry`, run `uv run python scripts/verify_dependencies.py` to check
core imports after installation.

Use `GET /health` to check whether the server responds. For LM Studio and
OpenAI API access, `GET /api/v1/chat/health` probes the provider's model list.
For ChatGPT plan access, it checks the local account and model selection only.
A healthy plan configuration does not confirm remote service availability.

FastAPI runs blocking comparison and provider calls in worker threads so
other requests can progress. Disconnecting an HTTP chat stream cancels
upstream reads even when the provider sends only keepalives.

## Router map

There is no `auth` router. Authentication is a single ASGI middleware wrapping every router (see below), not a mounted endpoint set.

| Router | Prefix | Tags | Source |
|---|---|---|---|
| telemetry | `/api/v1/telemetry` | telemetry | `api/v1/endpoints/telemetry.py` |
| circuit_domination | `/api/v1/circuit-domination` | telemetry | `api/v1/endpoints/circuit_domination.py` |
| comparison | `/api/v1/comparison` | comparison | `api/v1/endpoints/comparison.py` |
| chat | `/api/v1/chat` | chat | `api/v1/endpoints/chat.py` |
| strategy_warmup | `/api/v1/strategy` | strategy | `api/v1/endpoints/strategy_warmup.py` |
| strategy | `/api/v1/strategy` | strategy | `api/v1/endpoints/strategy.py` |

Two more mount points sit outside the router list:

- `GET /` and **`GET /health`**, unauthenticated liveness endpoints, registered directly on the `FastAPI` app in `main.py`.
- `/mcp`, the FastMCP Streamable-HTTP server, mounted only when `F1_MCP_ENABLED=true` (off by default). The chat pipeline reaches the same tools in-process regardless of this flag, so leaving it unmounted removes an open network surface, not a feature. See "Authentication" and "MCP-Driven Tool Routing" below.

## Authentication

Every router (and the `/mcp` mount, when enabled) sits behind a single shared-secret ASGI middleware, `ApiKeyMiddleware` (`backend/core/auth.py`, Security A1 / issue #224). It is intentionally pure ASGI rather than `BaseHTTPMiddleware`, because the latter buffers the whole response body and would break the SSE streams (`/chat/tool-message-stream`, `/simulate`).

- Header: `X-API-Key`, compared against the `F1_API_KEY` env var with `hmac.compare_digest`.
- Open paths: `/` and `/health` always pass unauthenticated (uptime probes). `OPTIONS` (CORS preflight) always passes.
- Safe-by-default when unset: if `F1_API_KEY` is not set, every other request also passes, this is the local-dev default. The dangerous combination is a non-loopback bind (`F1_HOST` other than `127.0.0.1`/`localhost`/`::1`) with no key set: `enforce_startup_security()` refuses to boot in that case rather than come up open on the network.
- WebSocket: gated the same way; an unauthorized WS handshake gets a policy-violation close (code 1008) instead of a 401 body.

This means `F1_API_KEY` and `F1_HOST` (see [Setup and deployment](#/setup)) are the two env vars that decide whether the backend is safe to expose beyond localhost.

## Rate limiting

Every prediction and strategy endpoint (and `/simulate`) sits behind an in-process token-bucket limiter (`backend/core/rate_limit.py`) keyed on client IP. No external dependency, a stdlib bucket is enough for a single-process local backend. Buckets are per-route, so hammering `/pace` does not exhaust the `/recommend` bucket. The four chat routes carry buckets too (capacity 10, 20/min), so the chat surface is metered as well.

| Route | Burst capacity | Refill rate |
|---|---|---|
| `/pace`, `/tire`, `/situation`, `/pit`, `/radio` | 20 | 60/min |
| `/pace-range`, `/tire-range`, `/rag` | 5 | 10/min |
| `/recommend` | 5 | 10/min |
| `/simulate` | 3 | 3/min |
| `/warmup` | 2 | 2/min |

An exhausted bucket returns `429` with a `Retry-After` hint. Set `F1_RATE_LIMIT_OFF=1` to disable limiting entirely (load tests, benchmarking). A token is consumed only at request admission, so a long-lived SSE stream (`/simulate`, `/chat/tool-message-stream`) is metered once and then runs unmetered.

## Telemetry endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/telemetry/data` | Fetch telemetry for year/gp/session/drivers |
| GET | `/api/v1/telemetry/gps` | List available GPs for a year |
| GET | `/api/v1/telemetry/sessions` | List sessions for a GP |
| GET | `/api/v1/telemetry/drivers` | List drivers for a session |
| GET | `/api/v1/telemetry/race-data` | Full-field featured-parquet frame for a GP (positions, lap times, inter-driver gaps), optionally filtered to driver codes |
| POST | `/api/v1/telemetry/prewarm` | Warm the session cache in the background; returns 202 immediately |
| GET | `/api/v1/telemetry/lap-times` | Lap times, compound, validity and personal-best flags |
| GET | `/api/v1/telemetry/lap-telemetry` | Sampled channels for a selected lap |
| GET | `/api/v1/circuit-domination` | Circuit coordinates and fastest-driver segments |

Use `year`, `gp` and `session` as required by the route. Pass multiple drivers as comma-separated codes. The optional `driver` filter on `/race-data` selects one driver.

A slower accurate lap can still be valid. Use `is_valid` to decide whether to include a lap and `is_personal_best` to identify the driver's best effort.

`/race-data` computes the inter-driver gap columns (`GapToCarAhead`, `GapToCarBehind`) over the whole field first, then applies the optional `driver` filter afterwards: a single-car frame has no second car to measure a gap against, so filtering before computing the gaps used to return `null` on every lap whenever a `driver` was supplied. The gap-annotated frame is cached per `(year, gp)`, since it is a pure function of the static featured parquet.

## Comparison endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/comparison/compare` | Compare fastest-lap telemetry between two drivers |

Both laps share a distance grid. Each driver's brake state comes from the
nearest recorded sample. A midpoint uses the earlier sample. Speed, throttle
and track coordinates still use linear interpolation.

## Chat endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/chat/health` | Provider probe or local ChatGPT plan configuration check |
| GET | `/api/v1/chat/models` | List models for the configured provider |
| GET | `/api/v1/chat/status` | Legacy stage lookup by request ID |
| POST | `/api/v1/chat/message` | Non-streaming chat message (raw LLM, no tools) |
| POST | `/api/v1/chat/stream` | Streaming chat response (raw LLM, no tools) |
| POST | `/api/v1/chat/tool-message` | Tool-aware chat -- JSON response |
| POST | `/api/v1/chat/tool-message-stream` | Tool-aware chat -- Server-Sent Events stream |

Chat uses LM Studio, the paid OpenAI API or a connected ChatGPT plan. Plan access requires the [native loopback launcher](#/setup) on port 5188. The web client sends the selected account and role settings with each turn and report. A stale selection returns HTTP 409 before inference. Tool-aware endpoints route through the **MCP-driven `chat_engine`** (see below); raw `/message` and `/stream` skip the tool layer and return whatever the model writes.

### MCP-Driven Tool Routing

The chat engine obtains the allowed tool catalog from FastMCP and dispatches calls in process. When a tool returns a result, the server sends the structured payload and a short summary. The model can then explain the result. The public MCP mount can stay disabled throughout.

The tool stream uses named SSE events. Each frame has an `event` field and a JSON `data` field. Clients can receive multiple `stage` and `token` events. A tool turn also produces `tool_result`. Read the final `done` payload for provider metadata and any error or fallback flag. The legacy `/chat/stream` endpoint sends plain text.

### Tool results and display hints

When a buffered chat request has no model reply, the server can return a
readable chat fallback with the `X-StratLab-Fallback: 1` response header.
The report action offers a retry instead of saving that message or a tool
receipt as a completed report.

Each tool is mapped to a `DisplayType` hint via `TOOL_DISPLAY_MAP` (`models/tool_schemas.py`); the frontend's chat renderer chooses a component based on the hint:

| DisplayType | Used by |
|---|---|
| `METRICS` | `predict_pace`, `predict_situation` |
| `STRATEGY_CARD` | `predict_tire`, `predict_pit`, `recommend_strategy` |
| `TABLE` | `analyze_radio` |
| `TEXT` | `query_regulations`, `list_available_gps`, `list_available_drivers`, `get_lap_range` |
| `CHART` | `get_lap_times`, `get_telemetry`, `compare_drivers`, `get_race_data` |

`chat_engine._trim_for_llm` caps long arrays before they are sent back to the LLM for summarisation; the unmodified payload still reaches the frontend on `tool_result.data` so charts retain the full series. The four telemetry tools are wired to `CHART` so the web app chat renders them as inline charts.

### Tool risk tiers and the chat allowlist (Security A2, #224)

`models/tool_schemas.py` classifies every dispatchable MCP tool into a `ToolRisk` tier: `READ_SAFE` (cheap, e.g. `predict_pace`), `READ_EXPENSIVE` (heavy but still read-only, e.g. `recommend_strategy`'s 500-sample Monte Carlo, or `query_regulations`'s RAG lookup), or `MUTATING` (writes/exports; none exist today). `CHAT_ALLOWED_TOOLS` is the default-deny set built from the first two tiers: a tool absent from `TOOL_RISK_MAP`, hallucinated by the LLM, or a newly added tool nobody classified yet, is refused by both `mcp_bridge` (before it reaches the LLM's tool list) and `chat_engine`'s dispatch guard (before it runs), and a `MUTATING` tool can never join the allowlist. The hard rule: no write/export tool may be added to the MCP server until it has a `TOOL_RISK_MAP` entry.

Every Phase 1 tool (`predict_pace`/`predict_tire`/`predict_situation`/`predict_pit`/`analyze_radio`/`recommend_strategy`) also normalises its `gp`/`driver`/`lap`/`year` arguments in `mcp_tools.py` before building the `lap_state` (`_normalize_gp_name`, `_normalize_driver_code`, `_normalize_lap`, `_normalize_year`). An unparseable lap number used to silently become lap 1 (#442); it now raises `ToolInputError`, which the `_catch_tool_input_error` decorator turns into a plain "X is invalid, here are the valid options" string for the LLM instead of a traceback, the same REFUSED shape the agent-level tool guards described in [Agents API reference](#/agents-api) already use.

### Compatibility

The web app receives progress through the tool stream. Existing clients can still send `X-Request-Id` and poll `/api/v1/chat/status` for a stage. The server clears the stage when the turn ends. The direct message and plain-text streaming routes remain available to clients that do not use tools.

## Voice endpoints (retired)

The `/api/v1/voice` router (STT, TTS and the STT to LLM to TTS pipeline) was retired in v2: it came from a course requirement and the web app ships without it. The complete pre-retirement implementation is preserved in the [`legacy_version` branch](https://github.com/VforVitorio/F1_Telemetry_Manager/tree/legacy_version) of the `F1_Telemetry_Manager` submodule. It is separate from the team-radio transcript pipeline, which remains active.

## Strategy endpoints (N25-N31)

The web app uses the strategy routes below to select races, run predictions and stream replay results. Arcade runs its [own strategy pipeline](#/arcade-strategy-pipeline) in process.

### `POST /api/v1/strategy/simulate`

Streams per-lap strategy decisions as Server-Sent Events, rate-limited to 3 requests/minute per client (see "Rate limiting" above).

```python
class SimulateRequest(BaseModel):
    year: int = 2025  # 2023-2025
    gp: str
    driver: str
    team: str
    driver2: Optional[str] = None  # Accepted for compatibility and ignored.
    lap_range: Optional[tuple[int, int]] = None
    risk_tolerance: float = 0.5  # 0-1
    no_llm: bool = False
    profile: str = "rich"  # rich or fast, ignored when no_llm is true
    provider: Optional[str] = (
        None  # Ignored for no_llm. Otherwise must match the configured provider.
    )
    interval_s: float = 0.0  # 0-10, artificial delay between laps
```

This endpoint simulates one driver. Supplying `driver2` does not select a rival
or add a gap to the summary. Use the CLI or Arcade for head-to-head strategy.
The comparison endpoint still uses both drivers.

The server checks the request before opening a stream. An unknown GP or invalid path returns 400. A missing race or driver returns 404, a provider conflict returns 409 and an invalid lap window returns 422. Unavailable data or an unconfigured required provider returns 503. Deterministic runs report `provider: null` in the start event.

Simulation sends JSON in a single SSE `data` field per frame. Read the event name from the JSON `type`. A successful replay sends `start`, a sequence of lap results and a final `summary`. A recoverable lap failure counts toward `error_laps`. A terminal failure after the stream opens can end it with an `error` frame instead.

Both SSE endpoints send a comment every 15 seconds while idle, including before the first result. Ignore comment lines beginning with `:` and wait for a complete frame before decoding JSON. Disconnecting stops further delivery.

### Prepare a race

`POST /api/v1/strategy/warmup` accepts a 2025 GP and returns the canonical event, model readiness and optional race-control readiness. An invalid GP returns 400, an overlapping request returns 409 and unavailable resources return 503. The endpoint allows two requests per minute.

### Metadata (GET)

| Path | Description |
|---|---|
| `/api/v1/strategy/available-gps` | GP names in the featured parquet |
| `/api/v1/strategy/available-drivers` | Driver codes for a GP |
| `/api/v1/strategy/lap-range` | Min/max lap for a driver at a GP |
| `/api/v1/strategy/lap-state` | Build a lap_state dict from parquet, agent-ready but not identical to the replay engine's (see below) |
| `/api/v1/strategy/radio-available-gps` | GPs with a recorded radio/RCM corpus |
| `/api/v1/strategy/radio-laps` | Laps with radio messages for a GP (optionally filtered by driver) |
| `/api/v1/strategy/radio-transcript` | Cached Whisper transcript for one driver/lap |

`/lap-state` also returns two Art. 30.5(m) (2024-25 numbering; it was 30.5(n) in 2023) stint-history keys the strategy layer's terminal-liability term depends on: `stint_flags` (the requested driver's `stops_made`, `compounds_used`, `mandatory_stop_pending`) and `rival_stop_pending` (a `{driver_code: mandatory_stop_pending}` map, one entry per rival in the response). Both come from `src/simulation/stint_history.py`, the same helper the replay engine calls, so the CLI, the Arcade and this endpoint read the same stop history and cannot disagree. Any of the three flags can be `null`: an unresolvable stint history (an invisible earlier stint that could hide a compound change) is reported as unknown rather than guessed.

`/radio-laps` and `/radio-transcript` cache their parquet and transcript-JSON reads in memory per `(year, gp)`, since the underlying radio corpus is static for the life of the process; the first request for a race pays the read cost, later ones are served from the cache.

### Where this `lap_state` differs from the replay engine's

Both producers emit the same five top-level keys plus the two stint-history ones, and every agent accepts either. They are **not** field-identical, and it is worth knowing which way, because a producer that diverged from this contract once made a whole strategy candidate permanently ineligible.

Measured on Lusail 2025 lap 30:

| | in `RaceStateManager` only | in this endpoint only |
|---|---|---|
| `driver` | `gap_to_leader_s`, `track_status`, `is_in_lap`, `is_out_lap` | `driver_number`, `gap_ahead_s` |
| `rivals[*]` | `gap_to_leader_s`, `speed_st`, `stint` | `gap_ahead_s` |

`weather.rainfall` also differs in type: this endpoint coerces it to `int`, the replay engine leaves it `None` when the reading is absent.

None of these are read by the projection, which needs `interval_to_driver_s` and `is_pitting`, and both producers emit those. A new consumer should read this table rather than assume the two are interchangeable.

### Agent endpoints (POST)

| Path | Request Body | Agent | Description |
|---|---|---|---|
| `/api/v1/strategy/pace` | `PaceRequest` | N25 | Lap time prediction + CI |
| `/api/v1/strategy/pace-range` | `PaceRangeRequest` | N25 | Batch predictions over a lap range (Model Lab chart) |
| `/api/v1/strategy/tire` | `TireRequest` | N26 | Tire cliff estimation |
| `/api/v1/strategy/tire-range` | `PaceRangeRequest` | N26 | Batch degradation over a lap range (actual vs predicted) |
| `/api/v1/strategy/situation` | `SituationRequest` | N27 | Overtake + SC probability |
| `/api/v1/strategy/pit` | `PitRequest` | N28 | Pit duration + undercut analysis |
| `/api/v1/strategy/radio` | `RadioRequest` | N29 | NLP radio pipeline |
| `/api/v1/strategy/rag` | `RagRequest` | N30 | Regulation retrieval |
| `/api/v1/strategy/recommend` | `RecommendRequest` | N31 | Full orchestrator pipeline |

`/tire-range` reuses `PaceRangeRequest`, same `{year, gp, driver, lap_start, lap_end}` shape as `/pace-range`, just routed to the TCN instead of the XGBoost model.

Every POST endpoint above (plus `/pace-range` and `/tire-range`) sits behind its own rate-limit bucket, see "Rate limiting" above.

### Request schemas

For a single lap, send the `lap_state` returned by the replay service. Set the season in `lap_state.session_meta.year`. Omission defaults to 2025. The recommendation request also accepts an explicit body `year`. Do not send a separate year query parameter for these POSTs.

- `/radio` accepts `radio_msgs` and `rcm_events` arrays alongside the lap state.
- `/recommend` can select a rival by driver code. Omit `gap_ahead_s` to derive it from the supplied lap state.
- `/rag` accepts a question and an optional regulation year. Omit the year to search across indexed seasons.

### Response schemas

Agent responses identify the agent and its result. Consult the operation's response schema in `/docs` for the expected fields and nullable values. Range endpoints return series for the requested interval.

### Error handling

FastAPI reports invalid request fields in a 422 response whose `detail` is a list of validation errors. The location identifies the offending field. Errors raised by a strategy agent use a structured `detail` object. For example, invalid pace input can produce the following response.

```json
{"detail":{"error":"invalid_request","agent":"pace","detail":"Invalid strategy input."}}
```

A missing resource can produce 404. A provider or data dependency that is unavailable can produce 503. Unexpected failures return a sanitized 500. Check the route in `/openapi.json` for its declared responses.
`/pace-range` and `/tire-range` also return `503` when the requested year's featured parquet is not cached, and `404` when the GP or driver is not found in it.

## CORS

`CORSMiddleware` allows a single origin: `FRONTEND_URL` (default `http://localhost:8501`), not a wildcard. Credentials are dropped (`allow_credentials=False`; the web app reaches the backend same-origin through its nginx / Vite `/api` proxy, so cross-origin browser requests are the exception, not the rule), and both the method and header allowlists are enumerated rather than `"*"`: `GET`/`POST`/`OPTIONS` and `Content-Type`/`Accept`/`X-Request-Id`. The `ApiKeyMiddleware` described under "Authentication" wraps CORS from the outside (registered after it in `main.py`), so an unauthenticated request is rejected before any CORS or routing logic runs; `OPTIONS` preflight is exempted so it still completes.

## Swagger / OpenAPI

Auto-generated at `http://localhost:8000/docs` when the backend is running.
