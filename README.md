<div align="center">

# F1 StratLab

### *Race strategy, decided by six agents.*

[![License](https://img.shields.io/github/license/VforVitorio/F1-StratLab)](LICENSE) [![Python](https://img.shields.io/badge/python-3.11.5%2B%20to%203.12-blue)](https://www.python.org/) [![CI](https://img.shields.io/github/actions/workflow/status/VforVitorio/F1-StratLab/ci.yml?branch=main&label=CI)](https://github.com/VforVitorio/F1-StratLab/actions/workflows/ci.yml) [![Docs](https://img.shields.io/github/actions/workflow/status/VforVitorio/F1-StratLab/docs.yml?branch=main&label=docs)](https://docs.f1stratlab.com/)

[![React](https://img.shields.io/badge/React-19-149eca)](https://react.dev/) [![Vite](https://img.shields.io/badge/Vite-8-646cff)](https://vite.dev/) [![PyTorch](https://img.shields.io/badge/PyTorch-2.0%2B-orange)](https://pytorch.org/) [![FastF1](https://img.shields.io/badge/FastF1-3.1%2B-red)](https://github.com/theOehrly/Fast-F1)

F1 StratLab is an open-source multi-agent AI platform for Formula 1 race replay and strategy decision support. Replay a full race lap by lap in an interactive 2D interface and watch six specialist agents and an orchestrator evaluate each eligible lap, covering tire wear, lap time, race situation, pit windows, team radio, and FIA regulations.

**Documentation: [https://docs.f1stratlab.com/](https://docs.f1stratlab.com/)**

[Landing page](https://vforvitorio.github.io/f1stratlab-web/) · [Full documentation](https://docs.f1stratlab.com/) · [Paper](documents/docs_legacy_strat_manager/F1_Strategy_Manager_AI.pdf) · [Hugging Face dataset](https://huggingface.co/datasets/VforVitorio/f1-strategy-dataset)

</div>

<div align="center">
  <a href="https://vforvitorio.github.io/f1stratlab-web/">
    <img src="documents/banner/f1_stratlab_logo.png" alt="F1 StratLab" width="700"/>
  </a>
</div>

<div align="center">
  <a href="docs/assets/demo/pitwall-demo.mp4">
    <img src="docs/assets/demo/pitwall-demo.gif" alt="F1 StratLab at Qatar 2025: the Safety Car arrives mid-lap, sixteen of twenty cars box, and the system calls PIT NOW" width="860"/>
  </a>
</div>

<div align="center">
  <sub>▶ <strong>Qatar 2025, lap 7.</strong> The Safety Car comes out mid-lap and sixteen of the twenty cars box. McLaren stays out. This is what the three windows were saying while that happened. <a href="docs/assets/demo/pitwall-demo.mp4">Full clip ▶</a> · <a href="https://vforvitorio.github.io/f1stratlab-web/#demo-carousel">all three surfaces on the landing page</a>.</sub>
</div>

<div align="center">

🏆 **Final Degree Project, completed June 2026 · graded 10/10 with Distinction (Matrícula de Honor) · unanimously recommended by the tribunal for publication as a research article.**

</div>

---

## What it is

The current release is [v2.7.18](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.18), published on 30 December 2026.

In Formula 1, strategic decisions must be made within seconds while juggling weather, tire wear, track position, and fuel. **F1 StratLab** packages a multi-agent AI system (six specialised agents coordinated by an orchestrator) plus a 2D race replay and a post-race analytics UI into a single repository. Data comes from FastF1 and OpenF1; models span XGBoost, TCN + MC Dropout, LightGBM, RoBERTa / SetFit / BERT-large, Whisper, and FIA RAG over Qdrant.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the one-page topology and [`docs/`](docs/) for the deep dives.

## Features

- Lap-by-lap 2D race replay with PITWALL and an optional Windows 3D view
- Six specialised strategy agents (pace, tire, race situation, pit, radio, regulations) plus a Monte Carlo orchestrator
- Explainable output: every recommendation exposes each agent's reasoning
- Team-radio transcription and NLP (Whisper, RoBERTa, SetFit, BERT-large)
- Retrieval over the FIA sporting regulations (Qdrant + BGE-M3)
- Live telemetry windows and post-race analytics
- Natural-language chat over a finished race
- Three ways to run it: CLI, Arcade, and the Web app (React SPA)

## Three surfaces, one codebase

| Surface                            | Command                                                                                                     | When to use                                                                                          |
| ---------------------------------- | ----------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| **CLI**                      | `f1-strat` (interactive wizard) · `f1-sim Melbourne VER "Red Bull Racing" --year 2025` (headless)                                                      | Headless Rich-based live inference panel for a single race. `f1-strat` opens an arrow-key menu (GP, driver, provider, head-to-head); `f1-sim` is the scripted form. |
| **Arcade** (primary live UI) | `f1-arcade --viewer --year 2025 --round 3 --driver VER --team "Red Bull Racing" --driver2 LEC --strategy` | Three windows off one stream: the 2D race replay plus PITWALL DATA and PITWALL AGENTS. No backend required. |
| **Web app** (post-race)    | `f1-webapp` (wraps `docker compose up` for local or API providers and runs natively for the ChatGPT plan)                                                               | React SPA (Vite + TypeScript + Tailwind + ECharts): telemetry dashboard, 60fps driver comparison, ML model lab, multi-agent pit-wall strategy, race analysis, and a streaming AI chat that renders tool results inline. Backed by FastAPI. |

### What the Arcade opens

Three windows off one shared stream, and the row below is **one moment on all three**: the lap the Safety Car arrives.

<table>
<tr>
<td width="33%" align="center">
  <img src="docs/assets/demo/pitwall-row-replay.gif" alt="The pyglet replay: twenty cars on the circuit outline with the Safety Car pill lit" width="100%"/>
  <br/>
  <sub><strong>Replay</strong> · where the cars are</sub>
</td>
<td width="33%" align="center">
  <img src="docs/assets/demo/pitwall-row-data.gif" alt="PITWALL DATA: the twenty-row timing tower, sector times and the own-car traces" width="100%"/>
  <br/>
  <sub><strong>PITWALL · DATA</strong> · what the timing screen says</sub>
</td>
<td width="33%" align="center">
  <img src="docs/assets/demo/pitwall-row-agents.gif" alt="PITWALL AGENTS: the decision band over the six specialist consoles" width="100%"/>
  <br/>
  <sub><strong>PITWALL · AGENTS</strong> · what it decided, and why</sub>
</td>
</tr>
</table>

The other two surfaces:

<table>
<tr>
<td width="50%" align="center">
  <a href="docs/assets/demo/cli-demo.mp4">
    <img src="docs/assets/demo/cli-demo.gif" alt="F1 StratLab CLI demo: headless Rich live inference panel" width="100%"/>
  </a>
  <br/>
  <sub><strong>CLI</strong>, headless Rich panel, one race, no GUI. <a href="docs/assets/demo/cli-demo.mp4">Play ▶</a></sub>
</td>
<td width="50%" align="center">
  <a href="docs/assets/demo/webapp-demo.mp4">
    <img src="docs/assets/demo/webapp-demo.gif" alt="F1 StratLab v2 web app demo: head-to-head 60fps replay, ML model lab, a multi-agent pit-wall call, and a streaming AI strategist rendering charts inline" width="100%"/>
  </a>
  <br/>
  <sub><strong>Web app</strong>, post-race analytics and the AI strategist. <a href="docs/assets/demo/webapp-demo.mp4">Full ~30s tour ▶</a></sub>
</td>
</tr>
</table>

## How to run

Source installs use `uv` on Windows, Linux and macOS. See the [platform prerequisites](INSTALL.md#prerequisites) for graphics, Node.js and the platform-specific ML wheels. The lock covers macOS 14+ on Apple Silicon. Strategy runs use 2025 race data.

The CLI installs from a source checkout with the Pillow compatibility override. The interactive wizard uses arrow keys to select the race, driver and provider.

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
uv tool install --overrides uv-overrides.txt .
f1-strat
```

Use [`f1-strat --doctor`](INSTALL.md#check-the-installation) to check local prerequisites without downloading models. For a scripted run use `f1-sim <gp_name> <driver> <team> --year <yyyy> --no-llm`.

For a source install with Arcade follower windows, build PITWALL before the `uv tool install` step. Release wheels already include the bundle. Follow the Arcade steps in [INSTALL.md](INSTALL.md) for a source build.

### Use your ChatGPT plan

After [installation](INSTALL.md), run `uv run --locked f1-chatgpt` from the checkout to connect an eligible account in the browser. Choose a saved account or **Continue with ChatGPT**, then pick a model and reasoning level for chat and specialists. Answer **Y** to configure the orchestrator separately or **N** to share those settings. Source installs with Arcade followers need the built PITWALL bundle. Release wheels include it.

For example, use GPT-6 Luna `low` for specialists and Luna `high` for the orchestrator if your account lists them. Check [usage limits](https://chatgpt.com/settings/usage) before starting a race. Connected apps can use extra credits if you allow them.

**Full Arcade simulation** uses `rich` for specialist explanations and the final recommendation. To reduce usage, replace `rich` with `fast`. Then only the orchestrator calls the model on events or at intervals. Both profiles keep the default 500 Monte Carlo simulations.

#### Windows PowerShell

```powershell
$env:F1_STRAT_PROFILE = "rich"
$env:F1_STRAT_RICH_CADENCE = "0"
uv run --locked f1-arcade --provider chatgpt
```

#### Linux and macOS (Bash or Zsh)

```sh
F1_STRAT_PROFILE=rich F1_STRAT_RICH_CADENCE=0 uv run --locked f1-arcade --provider chatgpt
```

In the Arcade menu, enable **Strategy**, choose **2025 → Round 23 · Lusail (Qatar)**, verify **ChatGPT (plan)** and press **Enter**. Leave out `--viewer` to see the menu.

See [profiles and a short trial](INSTALL.md#chatgpt-plan-on-this-computer) and [native Telemetry Chat](INSTALL.md#native-web-app-for-the-chatgpt-plan). Run `uv run --locked f1-strat` for the interactive CLI.

### Web app with Docker

For LM Studio, OpenAI API or browsing without inference, use a checkout with the Telemetry submodule.

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git && cd F1-StratLab
cp .env.example .env          # choose F1_LLM_PROVIDER for chat
docker compose up
```

Requires Python `>=3.11.5,<3.13`. Choose `chatgpt` for a connected plan, `lmstudio` for a local model or `openai` with `OPENAI_API_KEY` for separately billed API requests. Use `--no-llm` for deterministic strategy or data browsing. See [installation and data setup](INSTALL.md). In Telemetry, **Home → Set up session** saves the race selection and **Help** opens six Bahrain 2025 examples without a model request.

## Project layout

- [`src/arcade/`](src/arcade/): 2D race replay (pyglet) + the TCP broadcast the followers read
- [`src/pitwall/`](src/pitwall/): the two desktop windows (React in a webview, one stream client)
- [`src/agents/`](src/agents/): multi-agent orchestrator (N25 → N31)
- [`src/simulation/`](src/simulation/): `RaceReplayEngine` + `RaceStateManager`
- [`src/telemetry/`](src/telemetry/): FastAPI backend + React web app (post-race UI, git submodule)
- [`src/nlp/`](src/nlp/): radio transcription + sentiment/intent/NER pipeline
- [`src/rag/`](src/rag/): Qdrant retriever over FIA sporting regulations
- [`src/f1_strat_manager/`](src/f1_strat_manager/): CLI infrastructure (data bootstrap, GP slug resolver)
- [`scripts/`](scripts/): CLI entry points and maintenance tools
- [`docs/`](docs/): architecture, API reference, arcade guides (the docs site source)
- [`documents/dev_docs/diagrams/`](documents/dev_docs/diagrams/): draw.io diagram sources

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for dev setup, code-style rules, and the untouchable-files list. Bug reports, feature ideas, and data anomalies go through the templates under [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/).

## Related

This project is part of a broader F1 AI suite:

- [F1 StratLab (this repo)](https://github.com/VforVitorio/F1-StratLab): strategy engine
- [F1 Telemetry Manager](https://github.com/VforVitorio/F1_Telemetry_Manager): FastAPI backend + React web app (post-race UI), vendored here under [`src/telemetry/`](src/telemetry/) as a git submodule
- [F1 AI Team Detection](https://github.com/VforVitorio/F1_AI_team_detection): YOLOv12 team identification from race footage
- [F1 Strategy Dataset (Hugging Face)](https://huggingface.co/datasets/VforVitorio/f1-strategy-dataset): trained weights and processed race data
- [Thesis + IEEE technical report](documents/thesis/): the full TFG memoria and IEEE report (deep methodology, metrics, design rationale)

## About

**Final Degree Project (Trabajo Fin de Grado)**, Fourth year, Grado en Ingeniería de Sistemas Inteligentes. Feedback, suggestions and contributions are welcome via the issue templates.

## Cite this work

When F1 StratLab is useful in research, in writing or in a project, please cite it. GitHub's "Cite this repository" button reads the same [`CITATION.cff`](CITATION.cff), but here it is in full so it can be copied without leaving the page.

**BibTeX**

```bibtex
@software{vega_sobral_f1stratlab,
  author  = {Vega Sobral, V{\'i}ctor},
  title   = {{F1 StratLab}: an open multi-agent system for Formula 1 race strategy},
  year    = {2026},
  version = {2.0.1},
  url     = {https://github.com/VforVitorio/F1-StratLab},
  note    = {Documentation: https://docs.f1stratlab.com/}
}
```

**APA**

> Vega Sobral, V. (2026). *F1 StratLab: an open multi-agent system for Formula 1 race strategy* (Version 2.0.1) [Computer software]. https://github.com/VforVitorio/F1-StratLab

**Plain text**, a link is enough for a blog post or a talk:

> F1 StratLab by Víctor Vega Sobral, https://github.com/VforVitorio/F1-StratLab

When a project builds on a specific part, citing the version used helps: the strategy engine changes between releases, so the numbers in a v1 run are not the numbers in a v2 one. And using it for something is worth an issue or a message about it: that is the only way to find out where this ends up.

---

> **Disclaimer: no copyright infringement intended.** Formula 1, F1, and related marks are trademarks of Formula One Licensing B.V. and are used here for reference only. All race data is sourced from public APIs (FastF1, OpenF1) and is used strictly for educational and non-commercial purposes. This project is not affiliated with, endorsed by, or in any way officially connected to Formula 1, the FIA, or any F1 team.
