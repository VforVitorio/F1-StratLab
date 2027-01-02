# Setup and Deployment

## Prerequisites

- Python `>=3.11.5,<3.13` for the root project. The standalone telemetry
  submodule has its own Python 3.11-3.12 requirement.
- Node.js 20.19+ or 22.12+ and npm (for the React and PITWALL builds / dev servers)
- Docker and Docker Compose (for containerized deployment)
- LM Studio for local inference, an OpenAI API key for API billing, or an eligible ChatGPT account for native plan access. Data browsing and deterministic strategy work without an LLM.
- OpenGL and a platform webview for Arcade. Linux needs WebKitGTK to show the PITWALL windows.

## Local development

### 1. Clone and install

```bash
git clone https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
git submodule update --init --recursive   # src/telemetry/ is a submodule
uv sync --all-extras
```

`uv` is the project's package manager (the lockfile `uv.lock` is committed and CI runs `uv sync --frozen`); a bare `pip install -e .` will not resolve the pinned, CUDA-routed PyTorch wheel the way `uv sync` does. Tool and wheel installs also need the checked-in `uv-overrides.txt`: stable Arcade 3.3.3 declares Pillow 11.3, while the verified application environment uses Pillow 13.

### 2. Data

Run `uv run --no-sync f1-strat --doctor` to see which files are missing.
The check leaves the data directory alone and exits with code 1 if setup
is incomplete. Repeat it after downloading the data.

The interactive CLI lists all 24 rounds of 2025. Pick a race to prepare
its data before choosing a driver. Arcade shows preparation progress before
opening the replay. A first strategy run downloads about 5.79 GB for Melbourne,
including the shared models. A repeat run reuses the same files.

All three surfaces use `F1_STRAT_DATA_ROOT` when set. Relative paths start at
the process working directory, so use an absolute path when launching from
different directories. A checkout defaults to its `data/` folder. An installed
wheel defaults to `~/.f1-strat/data`. Use a writable directory and mount the
same directory into containers if you want to share a cache.

The wheel includes the Monte Carlo measurements from `data/mc_measured_v1.json`.
Place a reviewed `mc_measured_v1.json` in the selected data root to override
them for both simulation and evaluation. Restart after replacing that file.

Arcade also needs FastF1 timing and position data. If the official archive
requires sign-in, authenticate through FastF1 from an interactive terminal
or reuse a trusted local FastF1 session in `cache/fastf1` under the data root.
The strategy download alone cannot reconstruct car positions.

### Private radio transcripts

The application keeps Whisper transcripts under
`processed/radio_nlp/<year>/<slug>/transcripts.json`. To reuse a private copy
on another installation, point `F1_STRAT_TRANSCRIPTS_ROOT` to the directory
containing the year folders. Matching local transcripts take priority.
A complete cache skips the audio download. A recording without a matching
clip or transcript has no text. Keep the recordings and transcripts private.

By default the strategy worker prepares missing transcripts before the first
lap. Set `F1_STRAT_RADIO_MODE=on-arrival` to run local Whisper only when a
lap with uncached audio is requested. This can delay the decision for that
lap. Both modes release a message only once the sender has finished the recorded
lap. Without a reliable UTC origin, the CLI uses the earliest finish of each
lap and Arcade uses the selected driver's lap start. A radio may therefore
reach the next decision later than its original broadcast. This is a replay,
not a live race feed.
The backend simulation continues to use race control only.

### Replay profiles

Choose a provider separately from the inference profile. For example, with
a local LM Studio server and the race data available, run

```bash
f1-sim Melbourne NOR McLaren --laps 18-22 --provider lmstudio --profile fast
```

| Profile | Specialist work | Final recommendation |
|---|---|---|
| `rich` (online default) | Direct calculations and at most one explanation per active specialist | N31 synthesizes every eligible lap by default |
| `fast` | Direct calculations, alerts and regulation passages without specialist LLM calls | N31 on events, otherwise current Monte Carlo scores and deterministic safety rules |
| `--no-llm` | Offline pipeline without provider clients | Deterministic every eligible lap |

Set `F1_STRAT_PROFILE=fast` before starting Arcade or the CLI wizard. An
explicit CLI profile takes precedence. For the backend, send `"profile": "fast"`
in the simulation request. The offline flag (`no_llm` in the API) always wins.

Fast asks N31 on the first lap, after a gap, on a new alert or a change in
active agents, preferred strategy, tyre warning or Safety Car status. It
also asks N31 when a stop wins without a pit specialist plan, and checks
in every four quiet laps. Set `F1_STRAT_FAST_INTERVAL` to a
positive integer to adjust the interval. Each replay has its own history.

### Optional rich replay cadence in Arcade

Set `F1_STRAT_RICH_CADENCE=1` before starting Arcade to reuse a recent
stay-out explanation on quiet laps. Each eligible lap still runs the
specialists, evaluates strategies with 500 Monte Carlo draws and returns
one recommendation. PITWALL shows the source lap of the explanation alongside
the current scores. Conditional instructions such as “pit if a Safety Car
appears next lap” remain on the lap that issued them. The replay does not
repeat them as new instructions.

With the default interval of four laps, a synthesis on lap 10 is due again
on lap 14 at the latest. Set `F1_STRAT_RICH_INTERVAL` to `3`, `4` or `5` to
adjust it. A new recommendation is requested sooner if the previous plan
expires, an alert is present, or the race situation, tyre warning, active
specialists or leading strategy changes. Leave the option unset for fresh
reasoning on every eligible lap. CLI, backend, fast and offline replays
ignore this option.

### Online replay preparation and concurrency

- `F1_STRAT_PARALLEL_AGENTS=1` permits concurrent pace, tyre, situation and
  radio work in fast mode and with the standard OpenAI endpoint in rich mode.
  Cold radio initialization and rich runs with local or custom endpoints keep
  the two-stage schedule.
- `F1_STRAT_COMPUTE_WARMUP=1` prepares the provider and local regulation
  index before the first lap. This sends one potentially billable probe on
  successful preparation. Keep it unset to load those resources on demand.
  The backend setting belongs to the server operator.

### Backend preparation

Send `POST /api/v1/strategy/warmup` with `{"year": 2025, "gp": "Melbourne"}`
and the configured API key header. The backend logs preparation phases and
returns readiness for the selected race, local models and race control.
The call does not invoke an LLM. A concurrent warmup receives 409 and a
missing required asset receives 503. Check the backend logs and retry after
restoring the data or network connection.

For manual setup on the host, run the following command.

```bash
uv run python -c "from src.f1_strat_manager.data_cache import ensure_setup; ensure_setup(show_progress=True)"
```

Manual download is also supported:

```
https://huggingface.co/datasets/VforVitorio/f1-strategy-dataset
```

Place contents under `data/` at the repo root. Expected layout:

```
data/
  raw/2025/<GP>/laps.parquet
  processed/laps_featured_2025.parquet
  models/lap_time/                 -- N06 XGBoost
  models/tire_degradation/         -- N09/N10 TireDegTCN
  models/overtake_probability/     -- N12 LightGBM
  models/safety_car_probability/   -- N14 LightGBM
  models/pit_prediction/           -- N15 HistGBT + N16 undercut
  models/nlp/                      -- pipeline_config_v1.json
  models/agents/                   -- agent config JSONs
  rag/                             -- Qdrant index
  tire_compounds_by_race.json
```

### 3. Environment variables

Create a `.env` file at the repo root:

| Variable | Required | Default | Description |
|---|---|---|---|
| `FRONTEND_URL` | no | `http://localhost:8501` | Frontend URL, read by the backend for CORS |
| `F1_LLM_PROVIDER` | for LLM runs | unset | Choose `chatgpt` for native plan usage, `openai` for the API or `lmstudio` for local models. |
| `OPENAI_API_KEY` | only for `openai` | unset | Paid API key. ChatGPT plan users sign in through the browser. |
| `F1_STRAT_DATA_ROOT` | no | repo `data/` | Override the data directory. Any writable directory name is supported. |
| `F1_API_KEY` | no | unset | Shared secret for external API access. Without a key, requests must come from loopback or the private Compose network. |
| `F1_HOST` | no | `127.0.0.1` | Direct Uvicorn bind address checked by the startup guard. Compose binds `0.0.0.0` inside its private network. |
| `F1_PUBLISH_HOST` | no | `127.0.0.1` | Compose host interface for the backend port. Publishing beyond loopback requires `F1_API_KEY`. The web app stays on loopback. |
| `F1_MCP_ENABLED` | no | `false` | Mount the external `/mcp` Streamable-HTTP endpoint. The chat pipeline uses the same tools in-process regardless |
| `F1_CHAT_MAX_TOKENS` | no | `2048` | Server-side cap on completion tokens per chat turn |
| `F1_LLM_TIMEOUT` | no | `120` seconds for LM Studio, `60` for OpenAI | Telemetry chat request timeout. Set a finite value greater than 0 and at most 86,400 seconds. |
| `F1_RATE_LIMIT_OFF` | no | unset | Set to `1` to disable the per-route rate limiter (load tests only) |

The webapp client does not read `BACKEND_URL`. Its optional `VITE_API_BASE`
setting is read by Vite from the webapp build environment, not from the
repository-root `.env`. Leave it empty for the same-origin `/api` route; the
Vite dev proxy targets `http://localhost:8000` and nginx proxies `/api` in
Compose.

See [Backend API reference → Authentication](#/backend-api) for how `F1_API_KEY` and `F1_HOST` interact.

### 4. Run the backend

```bash
uv run --project src/telemetry python -m uvicorn backend.main:app --app-dir src/telemetry --host 127.0.0.1 --port 8000 --reload
```

Verify at `http://localhost:8000/docs` (Swagger UI).

> Compose binds the backend to `0.0.0.0` inside its private network so the web
> container can reach it. The API host port is published on
> `F1_PUBLISH_HOST`, which defaults to `127.0.0.1`. The web app is also
> published on loopback. The startup guard refuses a non-loopback API
> publication when `F1_API_KEY` is unset. Keep the defaults for local use.

### 5. Run the web app

```bash
cd src/telemetry/webapp
npm install && npm run dev   # Vite dev server, proxies /api to :8000
```

Open `http://localhost:5173`. The production path serves the built SPA
through nginx on `:8501` (see Docker below), launched with `f1-webapp`.

### 6. LM Studio (for LLM agents)

Set `F1_LLM_PROVIDER=lmstudio` and serve a model at `http://localhost:1234/v1`. For OpenAI, set `F1_LLM_PROVIDER=openai` and supply `OPENAI_API_KEY`.

## Native Telemetry with a ChatGPT plan

The commands below use the same syntax in Windows PowerShell, Linux Bash and macOS Zsh. Use the paired Telemetry submodule and meet the Node.js version listed above. From the parent repository root, prepare the backend and build the web interface once.

```sh
uv sync --project src/telemetry --locked
npm --prefix src/telemetry/webapp ci
npm --prefix src/telemetry/webapp run build
uv run --locked f1-webapp --provider chatgpt
```

Open [local Chat](http://127.0.0.1:5188/chat). Choose **ChatGPT plan** and select an existing account or **Continue with ChatGPT**. Review the permission in the system browser. Select **Load models**, choose the settings for **Chat and specialists** and **Orchestrator**, then **Save and start new chat**. Switching accounts clears this window's conversations and reports.

The CLI and Arcade can reuse the saved selection for the same operating system user. The CLI and Arcade environment overrides `F1_CHATGPT_CONNECTION_ID` and `F1_CHATGPT_MODEL` take precedence when set together. Keep OAuth tokens out of `.env`. If another window changes the settings, reopen the selector before sending. Stop the local server with Ctrl+C.

Check [ChatGPT usage](https://chatgpt.com/settings/usage) to control extra credits. A plan limit stops the affected request without switching to the paid API. For more details see [the CLI setup](#/getting-started) or [the Arcade walkthrough](#/arcade-quick-start).

## Docker deployment

```mermaid
graph TD
    U[browser] -->|":8501"| NG
    subgraph net["f1_network"]
        subgraph wsvc["webapp service"]
            NG[nginx<br/>serves the built SPA<br/>and reverse-proxies /api]
        end
        subgraph bsvc["backend service"]
            API["uvicorn backend.main:app<br/>:8000"]
        end
        NG -->|"/api -> backend:8000"| API
    end
    API -->|F1_LLM_PROVIDER| LLM[["OpenAI, or LM Studio<br/>on the host"]]

    V1["./src:/app/src :ro"] --> API
    V2["./data:/app/data :ro<br/>dataset and model assets"] --> API
    V3["./data/cache/fastf1 :rw<br/>FastF1 session cache"] --> API
    V4["./data/rag :rw<br/>Qdrant writes its on-disk index here"] --> API
    V5["backend_cache:/root/.cache<br/>named volume, survives a rebuild"] --> API
```

Qdrant runs on disk inside the backend process. FastF1 writes session data to
`data/cache/fastf1`; Compose mounts both that cache and `data/rag` as writable.
The browser only talks to `:8501`; nginx reverse-proxies `/api` to the backend.

`f1-webapp` wraps `docker compose up` on this file. `F1_STRAT_DATA_ROOT=/app/data` is what makes the container agree with a local checkout about where data lives.

Run Compose from the repository root or from `src/telemetry`. Both configurations mount the source and data directories. After editing backend code, run `docker compose restart backend` from the directory where you started the stack. For automatic reload during development, use the local Uvicorn command above.

### Root `docker-compose.yml`

```bash
docker compose up --build
```

Services:

- backend: FastAPI on port 8000. Volumes: `./src:/app/src:ro` (read-only source,
  agents import from here), `./data:/app/data:ro` (data and model assets),
  `./data/cache/fastf1:/app/data/cache/fastf1:rw` (FastF1 session cache), and
  `./data/rag:/app/data/rag:rw` (writable RAG index, N30 may write here).
- webapp: React SPA served by nginx on port 8501; `/api` is reverse-proxied to `backend`, so the browser stays same-origin. Depends on `backend`.

`uv run f1-webapp` wraps this compose invocation and prints the URLs.

The `:ro` mounts mean agents must handle `OSError` / `PermissionError` gracefully when they attempt to create export directories inside the container.

### Telemetry `docker-compose.yml`

```bash
cd src/telemetry
docker compose up --build
```

Same two services, with paths relative to `src/telemetry/` instead of the repo root. The cutover (#43) is done: the **webapp** owns `:8501` in both compose files and the Streamlit service is gone (the legacy Streamlit app was later removed from the repo entirely, #551).

### Webapp Dockerfile (multi-stage)

The webapp Dockerfile has two stages:

1. **bun-builder**: `bun install --frozen-lockfile && bun run build` of the Vite + React SPA
2. **nginx**: serves the built assets and reverse-proxies `/api` to the backend service

### Backend Dockerfile

The backend image uses Python 3.11 and copies the pinned `uv` binary from the
official uv image. It copies `pyproject.toml` and `uv.lock` before the backend
source so Docker can reuse the dependency layer. The dependency layer runs
`uv sync --frozen --no-dev --no-install-project` and uses CPU PyTorch wheels on
Linux. The container puts `/app/.venv/bin` on `PATH`, so the Compose command
and the image command execute the locked `uvicorn` installation.

The host data directory remains read-only, except for the nested
`data/cache/fastf1` mount used by FastF1. The RAG directory remains writable.

## Building the RAG index

Before using the RAG Agent (N30), build the Qdrant vector index:

```bash
uv run python scripts/build_rag_index.py
```

This processes FIA Sporting Regulations PDFs and stores embeddings in `data/rag/`.
It also writes `data/rag/index_manifest.json`, which records the source PDF
hashes, model, vector dimension, chunking parameters, indexed years, and point
count. To create only that metadata for an existing local index, without loading
the embedding model or changing Qdrant points, run:

```bash
uv run python scripts/build_rag_index.py --manifest-only
```

The retriever warns when an old index has no manifest and refuses a present
manifest whose model, collection, or vector dimension does not match.

The current maintained Sporting Regulations corpus covers 2023-2026. The 2026
source is the official FIA [Section B Sporting Regulations, Issue 08, published
5 August 2026](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_08_-_2026-08-05_7.pdf).
The builder recognises its `B5.13.1`-style article identifiers and records the
source hashes and chunking decision in the manifest.

To reproduce the eval-gated chunking check without replacing the production
collection:

```bash
uv run python scripts/benchmark_rag_chunking.py
```

## Network architecture (Docker)

```
                    f1_network (bridge)
                    |                |
    webapp:8501  ---+                +-- backend:8000
    (nginx + SPA)   |                |   (FastAPI + uvicorn)
                    +-- LM Studio --+
                        :1234 (host)
```

The webapp's nginx reverse-proxies `/api` to `http://backend:8000` (Docker service name), so the browser stays same-origin. LM Studio runs on the host machine and is accessed at `http://host.docker.internal:1234/v1` or via host networking.
