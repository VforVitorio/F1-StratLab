# Getting started

**F1 StratLab is an open-source (Apache-2.0) multi-agent system for Formula 1 race replay and strategy decision support.** Six specialist agents feed an orchestrator that scores eligible actions and returns a recommendation. For more on the system, see the [architecture overview](#/architecture).

The CLI runs strategy in a terminal, Arcade replays the race with PITWALL, and Telemetry opens post-race analysis in the browser.

<p align="center">
  <video src="/assets/demo/arcade-demo.mp4" poster="/assets/demo/arcade-demo-poster.jpg" width="760" autoplay loop muted playsinline preload="metadata" aria-label="F1 StratLab Arcade replay in action"></video>
  <br/>
  <sub>The <code>f1-arcade</code> replay: a 2D race with the strategy dashboard and live telemetry, all from one command.</sub>
</p>

## 1. Install from source

Clone the repository and install the command-line tools with `uv`. The override
is required because Arcade 3.3.3 still declares `pillow~=11.3.0`, while the
project uses Pillow 13. Plain `pip` cannot apply the override.

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
uv tool install --overrides uv-overrides.txt .
```

The project requires Python `>=3.11.5,<3.13`. Wheel `v2.7.6` was the first
release to require that range and carry `soupsieve>=4.1.3,<5`,
`pyarrow>=23.0.1,!=25.0.0,<26.0.0`, and the optional `tornado>=6.6.1,<7`
floor for Jupyter. Wheel `v2.7.5` does not carry those bounds; each wheel keeps
the metadata from its release. See [INSTALL.md](https://github.com/VforVitorio/F1-StratLab/blob/main/INSTALL.md)
for the override needed with a downloaded wheel.

The installation provides eight console entry points.

```bash
f1-strat       # interactive launcher (recommended starting point)
f1-chatgpt     # connect an account and choose plan models
f1-sim         # headless CLI simulation against a saved race
f1-arcade      # pyglet 2D replay plus the two PITWALL windows
f1-webapp      # source checkout, native ChatGPT or Docker Compose
f1-prefetch    # fill the arcade replay cache ahead of time
f1-eval        # regenerate the evaluation reports (registry, calibration, RAG, hygiene, projection, ...)
f1-pitwall     # attach the two PITWALL windows to an arcade already running
```

The wheel includes the `f1-webapp` command, but it cannot launch the web app
by itself because the wheel does not include `docker-compose.yml`. The entry
point wraps `docker compose up` for local or API inference and data browsing.
`uv run f1-webapp` starts the stack from a source checkout with its submodule
initialized. The native ChatGPT plan mode serves the built app on loopback.
The root `.env` is optional for data browsing.
Copy `.env.example` to `.env` to persist a provider.

`f1-prefetch` exists because the first launch of any given race builds its replay telemetry, which takes minutes. It runs the same preparation the arcade menu runs, for a whole season or a rounds spec, so the wait can be paid in advance rather than while somebody is waiting to watch:

```bash
f1-prefetch --year 2025                   # the whole calendar
f1-prefetch --year 2025 --rounds 1,3,5-8  # commas and ranges
f1-prefetch --year 2025 --with-radio      # also fetch the team radio the agents read
f1-prefetch --year 2025 --force           # check cached rounds and rebuild rejected replays
f1-prefetch --year 2025 --rounds 1 --refresh  # rebuild the Melbourne replay from FastF1
```

By default, prefetch skips existing files without reading the pickle and counts them as `unchecked (skipped)`. Use `--force` to run Arcade's normal preparation for those rounds. It reuses compatible replays and rebuilds rejected ones, for example after a cache version bump. Fresh builds, compatible current replays and legacy replays whose tyre windows match local timing count as `verified replay`.

Arcade's loader accepts a compatible legacy replay offline when local timing cannot corroborate its tyre windows. Prefetch counts these replays as `unverified replay`. Use `--refresh` to rebuild a selected replay from FastF1 even if the loader would accept the old file. The previous replay stays on disk if preparation is unavailable or the rebuild fails. When you pass both flags, `--refresh` takes precedence.

If any round fails and the run has no verified replays, prefetch returns exit code 1. Check the summary for unverified, unchecked or unavailable rounds, which can occur in a run that exits 0.

`f1-eval` and `f1-pitwall` are developer tools rather than end-user surfaces. The first writes versioned markdown and JSON reports under `documents/eval_reports/` (`f1-eval registry`, `f1-eval rag`, `f1-eval calibration`, `f1-eval all`, ...); the second opens the PITWALL windows against an arcade process that is already running, which is how the UI is developed without restarting the replay.

Run `f1-strat --doctor` to check the local installation without fetching models.
The CLI bootstraps models and common reference data on first use. Arcade reads
those model files from the local cache and fetches race and radio data as
needed. A source install with Arcade followers must build PITWALL before the
`uv tool install` command. Release wheels include the built bundle.
On a fresh cache, run a one-lap `f1-sim` command with `--no-llm` and
`--no-real-radios` before enabling `--strategy` in Arcade. Arcade does not
download model weights. A source checkout stores assets under `data/`; a
global tool install uses `~/.f1-strat/data/`.
  `F1_STRAT_DATA_ROOT` overrides the data directory. For the first-run Hub
  download, its final path component must be named `data` (for example
  `/mnt/f1/data`), because the downloaded files retain the repository's
  `data/...` paths. Both Compose files bind the checkout's `data/` directory to
  `/app/data` and set that container path explicitly, so a host override in
  `.env` does not relocate the Compose cache. Compose does not run the bootstrap;
  prepare the dataset and models before starting `f1-webapp`.

## 2. Set up development

From the source checkout above, install the development dependencies:

```bash
uv sync --all-extras
```

The source-only `dev` dependency group retains Experta for archived rule-engine notebooks. The published wheel and its optional `dev` extra omit it because active commands do not import the legacy engine.

`uv sync` reads `pyproject.toml`, resolves the lockfile and pulls the CUDA-routed PyTorch wheel automatically **on Windows**. Everything else, Linux and macOS included, resolves to the CPU wheel: CI runners and CPU-only Linux boxes were downloading about 5 GB of unused CUDA libraries, so the markers were narrowed deliberately (`pyproject.toml`, #251). Linux also selects `xgboost-cpu==3.2.0`. The macOS lock includes wheels for macOS 14+ on Apple Silicon. Arcade needs OpenGL and a platform webview. Linux requires WebKitGTK for PITWALL.

`uv sync --all-extras` does not cover one notebook. `N19_sentiment_vader.ipynb` is the VADER sentiment baseline that RoBERTa replaced, so nothing on the three surfaces reaches it, and nltk was dropped from the dependencies rather than waived against an advisory with no patched release (#1176). That notebook runs with `uv run --with nltk jupyter lab`.

Use the public `f1-sim` command to run strategy inference against a saved race:

```bash
uv run f1-sim Sakhir NOR McLaren --no-llm
```

`f1-sim` and `f1-strat` support strategy recommendations for the 2025 season only.
The same limit applies with `--no-llm` because the predictive models still run.
Telemetry queries and replay without strategy can still use other seasons when
data is available. Custom `--raw-dir` and `--featured` paths must also identify
the 2025 season.

### Use a ChatGPT subscription

On Windows, Linux or macOS, run `uv run --locked f1-chatgpt` from the checkout. Choose an authorized account or **Continue with ChatGPT**, then approve access in the browser. Choose a model from your account and type a supported reasoning level. Press Enter to use the model default. Answer **N** to share these settings with the orchestrator or **Y** to configure it separately.

Setup sends no prompts. Model availability depends on the connected account. A plan limit stops the affected request without switching to the paid API. Connected apps may use extra credits when enabled in [ChatGPT usage settings](https://chatgpt.com/settings/usage).

- For the interactive CLI, run `uv run --locked f1-strat` and select ChatGPT.
- For one scripted lap, run `uv run --locked f1-sim Lusail NOR McLaren --laps 8-8 --profile fast --provider chatgpt`.
- For a visual replay, follow the [Qatar walkthrough for PowerShell, Bash and Zsh](#/arcade-quick-start). Choose `rich` for the full agent workflow or `fast` for selective orchestrator calls.
- For chat, see [native Telemetry setup](#/setup). It shares the saved selection with Arcade and the CLI on this computer.

To change models, run setup again. To disconnect an account, run `uv run --locked f1-chatgpt --sign-out`.

Both `f1-sim` and `f1-strat` support `--version`. Lap selections must be
positive and ascending. The CLI rejects a range beyond the selected driver's
recorded laps before model warmup.

## 3. Docker

For a reproducible all-in-one setup, see [Setup and deployment](#/setup) for the Docker compose recipe that boots the FastAPI backend and the React web app in one command. Qdrant runs on-disk inside the backend process rather than as its own container, so there is nothing extra to start.

## Where to next

- New to the architecture? Start at [Architecture overview](#/architecture).
- Want to see the agents in action? Open [Arcade quick start](#/arcade-quick-start).
- Looking for an API to call from external code? Jump to [Multi-agent system](#/agents-api).
- Curious about the numbers in the thesis? See [Thesis results](#/thesis).

## FAQ

### Do I need a GPU?

No, but it helps. `uv sync` pulls the CUDA-routed wheel **on Windows only**; Linux and macOS get the CPU build, so out of the box the stack runs on CPU almost everywhere. A GPU mainly accelerates Whisper radio transcription and the TCN tire model, the benchmark latencies on the [thesis results](#/thesis) page (Whisper 233.9 ms, NLP pipeline 42.1 ms) are GPU figures; on CPU it is slower but fully functional.

### Why is the first run slow?

The CLI downloads models and reference data on first use. Arcade loads model
files from the cache and fetches replay data and the selected GP's radio corpus
when needed. Docker Compose does not bootstrap these assets. The simulation
also warms Whisper and the agents before lap 1. `--no-llm` skips the LLM path;
`--no-real-radios` skips the real radio corpus and Whisper transcription, while
`--radio-every` can still generate synthetic messages.

The radio agent ignores empty transcripts and messages made up entirely of
noise or silence markers. Short and repeated calls remain eligible. Official
race-control messages follow separate rules. Whisper scores stay in the
private cache. When a recording arrives late, the next replay waits until
the recorded recognition time before showing its text. Older transcripts
without that timestamp follow the sender's lap timing and need no bulk refresh.
Before running an older version against this cache, back up the transcript
directory or point the older version at a separate writable cache. Older
writers can discard recognition scores and alternate model results.

`f1-strat` starts its worker after successful 2025 preflight. Later runs in
the same wizard session can reuse cached models when the provider mode stays
the same. A provider mode change starts a new worker after preflight.

### Which LLM providers are supported?

Choose `chatgpt` for your subscription, `lmstudio` for a local model or `openai` for API billing. The wizard also offers **No LLM**. See [provider configuration](#/setup).

### Do I need an API key?

Only the paid OpenAI API provider requires `OPENAI_API_KEY`. ChatGPT uses browser authorization. LM Studio runs locally. With `--no-llm`, the ML models and Monte Carlo simulation still produce recommendations.
