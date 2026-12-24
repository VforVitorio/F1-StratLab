# Install Guide: F1 StratLab

The CLI and Arcade can be installed as `uv` tools. The web app runs from a
source checkout. It runs natively for the ChatGPT plan and uses Docker Compose
for OpenAI API, LM Studio or browsing without inference. The Arcade setup below
builds the PITWALL UI before installing the tool.

---

## Release artifacts

For releases that include `release-artifacts.json`, match the wheel's SHA-256
to the digest in that file. The manifest identifies the exact release commit,
the Telemetry commit bundled in the wheel and the Hugging Face dataset commit.
F1 StratLab publishes its race data and trained weights in that same snapshot.
Manual rebuilds require a tag containing the verifier and an immutable dataset
revision. Earlier releases keep their original assets.

First-run downloads use the pinned snapshot. Use a fresh directory ending in
`data` for `F1_STRAT_DATA_ROOT` to reproduce a release without reusing files
from an earlier installation. The pin does not replace existing local files
or cover external checkpoints such as RoBERTa and Whisper.

### Upgrading an existing N14 cache

The safety car model now counts each previous race once when computing the
cluster prior. Its classifier, calibrator, feature manifest and labeled laps
must come from the same snapshot. To keep your existing data, point
`F1_STRAT_DATA_ROOT` at a new empty directory ending in `data` and run the
[installation check](#check-the-installation). Keep that setting for later
sessions. The first run downloads the full starter dataset.

## Prerequisites

- Python **3.11.5 or later in the 3.11 series, or 3.12** (the project pins
  `>=3.11.5,<3.13` in `pyproject.toml`; CI tests both minor versions).
- `OPENAI_API_KEY` in a `.env` at the repo root (or exported in the shell)
  when using the OpenAI API. Choose a provider explicitly for LLM runs.
  See [LLM provider, per surface](#llm-provider-per-surface).
- For the optional Compose web app, install **Docker Desktop** (Windows/Mac)
  or Docker with the Compose plugin (Linux).
- For Arcade: a working OpenGL graphics stack and a platform webview. Linux
  also needs the WebKitGTK system dependency.
- Node.js 20.19+ or 22.12+ and npm to build PITWALL or the native Telemetry
  web app, or to run the web app development server.
- For CLI and Arcade tool installs from source, use [`uv`](https://docs.astral.sh/uv/).
  `uv tool install` reads the platform markers in `pyproject.toml`: Windows
  selects CUDA 13.0 Torch and standard XGBoost; Linux selects CPU Torch and
  `xgboost-cpu==3.2.0`; macOS selects CPU Torch and standard XGBoost, whose
  wheel has no GPU support. The current lock includes Torch wheels for macOS
  14+ Apple Silicon; that path has not been run on a Mac. Plain `pip` and
  prebuilt wheel installs do not read `[tool.uv.sources]`, so they do not
  select the CPU Torch index automatically.
- Pillow is locked at 13.0.0. Arcade 3.3.3 still declares
  `pillow~=11.3.0`, so pass the checked-in `uv-overrides.txt` file to
  `uv tool install` for source and wheel installs. Plain `pip` cannot apply
  the override.
- **First-run budget**: the CLI bootstrap downloads models and reference data
  from Hugging Face (about 7-8 GB over a session; keep ~15-20 GB free). Arcade
  reads model files from that cache and fetches race data and radio assets as
  needed. The first replay may also fetch an extra ~1.5 GB Whisper checkpoint.
  Cached assets are reused; another GP may need its radio corpus on first use.

---

## LLM provider, per surface

For a persistent choice, uncomment one `F1_LLM_PROVIDER` line in the root
`.env` or export the variable. Use `lmstudio` for a local model, `openai`
with `OPENAI_API_KEY` for paid API requests, or `chatgpt` for the local plan
integration described below. A key alone never selects OpenAI.
Where supported, `--no-llm` takes precedence over `--provider`, which overrides
the configured choice for one run. Scripts must set a provider before using an LLM.

### ChatGPT plan on this computer

From a prepared checkout on Windows, Linux or macOS, run this once per operating system user. If you already saved your settings in Telemetry, skip to the launch commands.

```sh
uv run --locked f1-chatgpt
```

1. Choose an **authorized** account by number. For a new connection, choose **Continue with ChatGPT**, approve access in the browser and return to the terminal.
2. Select the model for chat and specialists by name in the numbered list. The order can change. If available, choose `gpt-6-luna` and type `low`.
3. At **Choose different settings for the orchestrator?**, answer **Y** to choose a model and reasoning level for N31 separately. For example, choose `gpt-6-luna` again and type `high`. Answer **N** to reuse the specialist settings and conserve quota.
4. Check the saved choices and [ChatGPT usage limits](https://chatgpt.com/settings/usage). Setup sends no prompts. Model requests use your plan and can consume extra credits if you allow them. There is no automatic switch to paid API billing.

If you installed the global tool, use `f1-chatgpt` and `f1-arcade` directly instead of prefixing the commands with `uv run --locked`. Select **ChatGPT** in the `f1-strat` wizard or **ChatGPT (plan)** in Arcade. Provider choice and model choice are separate.

| Profile | Specialist explanations | Final recommendation |
|---|---|---|
| `rich` | Active specialists use the selected model where applicable. Pace stays local. | N31 uses the orchestrator model on each eligible lap with cadence reuse off. |
| `fast` | Specialists run locally. | Only N31 calls the model, on events or at the configured interval. Other laps use deterministic synthesis. |
| `--no-llm` | Local only. | Deterministic, without a model request. |

All three keep the local predictions and the default 500 Monte Carlo simulations. A reasoning level such as `high` controls the selected model's work per request. It does not change the simulation count.

#### Windows PowerShell

```powershell
$env:F1_STRAT_PROFILE = "rich"
$env:F1_STRAT_RICH_CADENCE = "0"
uv run --locked f1-arcade --provider chatgpt
```

These settings last for the current PowerShell session. Use a fresh terminal to return to your previous defaults.

#### Linux and macOS (Bash or Zsh)

```sh
F1_STRAT_PROFILE=rich F1_STRAT_RICH_CADENCE=0 uv run --locked f1-arcade --provider chatgpt
```

The shell variables on this line apply only to this launch. Arcade needs a graphical desktop. Linux also requires WebKitGTK for PITWALL. See the platform requirements above for macOS support.

For a short trial, enable **Strategy** in the menu, select **Round 23 · Lusail** and **NOR / McLaren**, check **ChatGPT (plan)** and press **Enter**. Watch two or three laps. Use **Space** to pause and **Esc** to exit. If you prefer a single scripted lap, this command works on all three platforms.

```sh
uv run --locked f1-sim Lusail NOR McLaren --laps 8 --profile fast --provider chatgpt
```

Run `uv run --locked f1-chatgpt` again to change models. Restart an active simulation to use new settings. If the browser says to return to F1 StratLab, check the terminal for the authorization result. If it reports an invalid identity token, wait a moment and retry the saved account. Never paste an authorization code or token into chat. To disconnect, run `uv run --locked f1-chatgpt --sign-out`.

Follow the [native web app setup](#native-web-app-for-the-chatgpt-plan) to
configure the same local account and models from Telemetry Chat.

For CLI and Arcade automation, set both `F1_CHATGPT_CONNECTION_ID` and
`F1_CHATGPT_MODEL` to override the saved selection. Optional overrides are
`F1_CHATGPT_EFFORT`,
`F1_CHATGPT_ORCHESTRATOR_MODEL` and `F1_CHATGPT_ORCHESTRATOR_EFFORT`.
Keep OAuth credentials out of the environment and repository.

### Provider precedence

| Surface | Reads `.env` | Provider when nothing is set | Overridden by | Model |
|---|---|---|---|---|
| `f1-sim` | repo root, source checkout only | No default | `--provider openai\|lmstudio\|chatgpt`, or `--no-llm` | OpenAI/LM Studio use `F1_LLM_MODEL_AGENTS` and `F1_LLM_MODEL_ORCHESTRATOR`. ChatGPT uses the plan selection. |
| `f1-strat` | repo root in a source checkout (`scripts/f1_cli.py`) | the wizard's LLM-mode pick, which highlights "No LLM" | the wizard selects the worker's mode via `--provider` or `--no-llm` (`scripts/cli/runner.py`) | as `f1-sim` |
| `f1-arcade`, `f1-pitwall` | `f1-arcade` uses python-dotenv's search from `src/arcade/main.py`; `f1-pitwall` inherits its process environment | No default | `--provider` or `--no-llm` for Arcade | as `f1-sim` for Arcade; none for PITWALL |
| `f1-webapp` chat tab | launcher reads root `.env` for provider selection. The native ChatGPT backend reads its launch environment. | No default | `--provider` or `--no-llm` override `F1_LLM_PROVIDER` | ChatGPT uses the saved specialist model and effort. OpenAI/LM Studio use `OPENAI_CHAT_MODEL` (default `gpt-5.4-mini`). |
| backend `POST /simulate` | repo root, then `src/telemetry/.env` as an override | No default | `F1_LLM_PROVIDER`; optional request `provider` must match for LLM runs, otherwise HTTP 409 | as `f1-sim` |

### Configuration precedence

Interactive CLI launches can offer to save a missing provider in `.env`.
The prompt saves only the provider name after confirmation. Arcade offers a
provider selector for strategy runs. Set `F1_LLM_PROVIDER` to remember it.
For unattended runs, supply a provider or choose deterministic mode.
The alert judge (`f1-eval alert-llm`) requires an explicit environment setting.

The shell takes precedence over the root `.env`. For a directly launched
Telemetry backend, `src/telemetry/.env` can override both. The native
ChatGPT launcher disables backend dotenv loading. `POST /simulate` uses the provider configured
for the backend process. For LLM runs, its optional `provider` field must match that value;
a different value returns HTTP 409 before the SSE stream starts. To change the
provider, update `F1_LLM_PROVIDER` and restart the native backend or recreate the Compose backend with `docker compose up -d --force-recreate backend`. Requests never change
the process environment or cached strategy clients.

**A global tool install does not read the checkout's `.env`.** In a source
checkout, `f1-sim` and `f1-strat` load the repo-root file. `f1-arcade` uses
python-dotenv's default search from its module path. Set variables in the
process environment for a global install; `f1-sim` also accepts `--provider`.

The Telemetry chat backend reads `F1_LLM_TIMEOUT` in seconds. Its default is
120 seconds for LM Studio and 60 for OpenAI. Set a finite value greater than
0 and at most 86,400 seconds. An invalid value stops backend startup
with a configuration error.

OpenAI and LM Studio strategy requests default to `gpt-4.1-mini` for sub-agents
and `gpt-5.4-mini` for the orchestrator. Use `F1_LLM_MODEL_AGENTS` and
`F1_LLM_MODEL_ORCHESTRATOR` to override those defaults.

---

## CLI, headless strategy replay with Rich live panels

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
uv tool install --overrides uv-overrides.txt .
f1-strat
```

This guide uses `f1-strat` (the interactive wizard with race, driver, lap,
provider and rival pickers) and `f1-sim` (the headless argparse form). The
wizard filters the driver and rival lists to the selected race and resolves
each team from `data/raw/<year>/<gp>/laps.parquet`. Lap selections must be positive,
ascending, and within the driver's recorded race data. The headless entry
checks lap syntax and range before loading the simulation runner. Both commands
support `--version`.

### Check the installation

Run `f1-strat --doctor` before opening the wizard. In a checkout, use
`uv run --no-sync f1-strat --doctor` after installing the dependencies.
The check reports missing packages, local data, disk space and CPU or CUDA
availability. A checkout also needs the telemetry submodule.

An empty data directory gives exit code 1. To download the data and test
three laps without a model provider, run the following commands.

```bash
f1-sim Melbourne NOR McLaren --year 2025 --laps 5-7 --no-real-radios --no-llm
f1-strat --doctor
```

Look for `All 3 lap(s) OK` and a diagnostic exit code of 0. The diagnostic
itself never downloads assets or calls a model. It checks for a key when
OpenAI is selected and can probe a local LM Studio port. Neither check
confirms that a model can answer. An unset provider is fine for `--no-llm`.

Prefer the scripted form for demos and CI:

```bash
f1-sim Suzuka VER "Red Bull Racing" --year 2025 --no-llm
```

`f1-strat` and `f1-sim` support strategy recommendations for the 2025 season only.
`--no-llm` skips LLM synthesis, but the predictive models still run, so the same
season limit applies. Telemetry queries and replay without strategy can still use
other seasons when data is available. Custom `--raw-dir` and `--featured` paths
are accepted when the race metadata and featured parquet both identify 2025.

Use `f1-sim --help` for the public command's options. The console command maps
to `scripts.f1_sim:main`, which delegates to
[`scripts/run_simulation_cli.py`](scripts/run_simulation_cli.py), the protected
internal runner from the original TFG prototype.

`f1-strat` starts a worker only after the 2025 preflight succeeds in the
parent. A live worker handles later runs in the same session for the same
provider mode. A mode change replaces the process. If startup fails before
`RUN` sending begins, the wizard can invoke `f1-sim` once. If that process
starts, its exit status is reported and lap outcomes remain unknown to the
parent. If the process cannot start, the wizard reports that no run took place.

Already installed from a source checkout? `uv sync && uv run f1-strat`
(or `uv run f1-sim ...`) works too.

---

## Arcade, 3-window race replay + live dashboard + telemetry

```bash
set -e
git clone https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
cd src/pitwall/ui
npm ci && npm run build
cd ../../..
uv tool install --overrides uv-overrides.txt .
# First run: populate the model cache used by Arcade strategy mode.
f1-sim Suzuka VER "Red Bull Racing" --year 2025 --no-llm --no-real-radios --laps 1-1
f1-arcade --viewer --year 2025 --round 3 --driver VER --team "Red Bull Racing" --driver2 LEC --strategy
```

The PITWALL bundle is ignored build output, so it must be built from the
checkout before installation for the two PITWALL windows to open.

Three windows spawn from that one command:

1. Arcade replay (pyglet), track · leaderboard · weather · driver info
2. **PITWALL · AGENTS**, orchestrator + 6 agent cards + charts
3. **PITWALL · DATA**, status strip, timing tower, bests, own-car traces,
   race pace and race trace

The two PITWALL windows are React built to static files and hosted in the
platform webview, in one subprocess sharing a single stream client. They
replaced a PySide6 pair.

Use Tab to focus a PITWALL chart. Left and Right inspect one lap at a time,
or one metre in TRACES. Hold Shift in TRACES to move 100 metres. In RACE PACE,
Left and Right change drivers and Up and Down change laps. Home and End jump
to the boundaries. Escape clears the reading and Tab moves on.

**Docker is NOT recommended for Arcade**: pyglet and the platform webview need a
host OpenGL context and a native display. Cross-platform X forwarding from a
container is fragile on Windows / Mac and has no benefit over a local
install. Use `uv tool install` and run on the host.

See [`docs/pages/arcade-quick-start.md`](docs/pages/arcade-quick-start.md) for the
controls legend, troubleshooting and window tour.

---

## Web app, post-race analysis UI (backend + React SPA)

### Native web app for the ChatGPT plan

Run these commands from the parent checkout with its paired Telemetry revision.
The web launcher requires the source checkout even if the CLI and Arcade are
installed as tools. The native server needs the Telemetry virtual environment at
`src/telemetry/.venv` and a production frontend build.

```sh
git submodule update --init --recursive
uv sync --project src/telemetry --locked
npm --prefix src/telemetry/webapp ci
npm --prefix src/telemetry/webapp run build
uv run --locked f1-webapp --provider chatgpt
```

Open [Chat](http://127.0.0.1:5188/chat) and choose **ChatGPT plan**. Select a
saved account and choose **Load models**, or choose **Continue with ChatGPT**
and authorize the app in the system browser. Save the model and effort for
**Chat and specialists** and any orchestrator override before sending a message.
These settings are shared with CLI and Arcade on the same computer. Stop the
local server with Ctrl+C.

### Optional Docker Compose web app

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
uv run f1-webapp --no-llm     # browse data without inference
```

For inference in Compose, pass `--provider lmstudio` or `--provider openai`.
Set `OPENAI_API_KEY` for the OpenAI API. Use the native launcher for a ChatGPT
plan. It keeps ChatGPT authorization on the host.

`--recurse-submodules` is required: both containers build from `src/telemetry`,
which is empty without it. Root Compose can start without a provider for data browsing.
The backend reads race data
from `./data`; Compose mounts the dataset read-only and gives FastF1 and RAG
their own writable cache mounts. Seed the required dataset and model assets on
the host first (see [Data bootstrap](#data-bootstrap)) or the data endpoints
return 404.

Opens:

- React web app at `http://localhost:8501`
- FastAPI backend at `http://localhost:8000`

The backend container mounts `./src/telemetry` so its edits reload without a
rebuild; the web app ships as a built nginx image (rebuild to pick up frontend
changes, or use the dev server below). `.env` at repo root is picked up by the
backend image.

To run the Vite development server against a backend on port 8000:

```bash
cd src/telemetry/webapp
npm install && npm run dev   # Vite dev server, proxies /api to :8000
```

The legacy Streamlit app has been removed from the repo (the `f1-streamlit`
entry point with it); it survives in git history and in the `legacy_version`
branch. `f1-webapp` is the single launcher for the post-race surface.

---

## Data bootstrap

Source checkouts use `data/`. Global CLI and Arcade installs use
`~/.f1-strat/data/`, unless `F1_STRAT_DATA_ROOT` overrides the location.
Docker maps the host's `./data` to `/app/data`.

- `data/processed/laps_featured_<year>.parquet`, featured lap data
- `data/raw/<year>/<Location>/`, per-race FastF1 pickle cache
- `data/processed/race_radios/<year>/<slug>/`: OpenF1 radio corpus +
  `rcm.parquet` for Race Control messages
- `data/tire_compounds_by_race.json`, canonical per-year GP calendar
  and compound allocation

The CLI and Arcade call `ensure_radio_corpus()` and populate the FastF1 cache
when needed, then reuse cached files. A different GP may still need its radio
corpus on first use. Docker Compose does not bootstrap the Hugging Face
dataset or model assets, so prepare them on the host before startup. The
FastF1 and RAG cache mounts remain writable inside the backend container.

Prepare the dataset and model assets on the host before `docker compose up`,
either by running the CLI path once (`uv run f1-sim Melbourne VER "Red Bull Racing" --year 2025 --no-llm --laps 1-1`)
or directly:

```bash
uv run python -c "from src.f1_strat_manager.data_cache import ensure_setup; ensure_setup(show_progress=True)"
```

---

## Verification commands

After install, a quick sanity:

```bash
# CLI path — runs one lap with no LLM spend
f1-sim Melbourne VER "Red Bull Racing" --year 2025 --no-llm --laps 1-1

# Arcade path — opens the replay with strategy pipeline warmup
f1-arcade --viewer --year 2025 --round 3 --driver VER --team "Red Bull Racing" --strategy

# DRS zones audit (cross-check against FIA 2025 Event Notes)
python scripts/verify_drs_zones.py --year 2025 --summary
```

---

## Uninstall

```bash
uv tool uninstall f1-strat-manager
docker compose down      # from the repo root for the web app stack
```
