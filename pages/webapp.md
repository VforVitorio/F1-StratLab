# Web app

Telemetry is the React and FastAPI app for post-race analysis. It replaced Streamlit in v2.0.0. Arcade and PITWALL handle live replay.

## Launching it

```bash
f1-webapp --no-llm
```

The launcher wraps `docker compose up` for data browsing, LM Studio and OpenAI API access. Compose publishes FastAPI on `:8000` and nginx on `:8501` on loopback. Nginx proxies `/api` to FastAPI on the same origin. Start it from the parent checkout after initializing the Telemetry submodule and preparing the data.

`f1-webapp --help` works without Docker installed, so the options can be read before committing to a pull.

For chat and LLM simulations, configure `F1_LLM_PROVIDER=lmstudio` or `F1_LLM_PROVIDER=openai` in the backend environment. Restart a native backend. With Compose, rerun `f1-webapp` or use `docker compose up -d --force-recreate backend` to apply the new environment. OpenAI also requires `OPENAI_API_KEY`. Browsing telemetry needs neither provider.

For plan access, build the Telemetry frontend and run `uv run --locked f1-webapp --provider chatgpt` from the parent checkout. In [local Chat](http://127.0.0.1:5188/chat), choose **ChatGPT plan** and complete browser authorization. The native launcher uses the local account and shares model settings with CLI and Arcade. See [native setup](#/setup#native-telemetry-with-a-chatgpt-plan).

## What is in it

**Home → Set up session** saves a year, Grand Prix, session and optional drivers. **Help** in the navigation rail opens six static Bahrain 2025 examples from any page. The tour leaves the saved session and chat draft in place and makes no model requests. Comparison waits for **Compare** before loading results.

The nav rail (`webapp/src/app/Rail.tsx`) groups six tabs into three sections.

| Section | Tab | What it answers |
|---|---|---|
| Telemetry | Dashboard | What the car did, lap by lap: speed traces, sector times, tyre life |
| Telemetry | Comparison | Two drivers at 60 fps over the same lap, synchronised |
| Telemetry | Lab | The ML models themselves, with their calibration and thresholds |
| Pit wall | Strategy | The strategy surface: scenarios, projections and the decision trail |
| Pit wall | Race | The multi-agent pit-wall call for any lap, with each agent's reasoning |
| Assist | Chat | Natural language over the finished race, streaming, rendering tool results inline |

The Chat tab is an MCP client: it reaches the same fourteen tools the agents expose, so an answer about lap 32 runs the same code path the Race tab does rather than a parallel implementation.

## How it relates to the other surfaces

All three surfaces call one shared inference engine, `src/strategy/inference/engine.py::run_lap`. The web app reaches it over HTTP through the backend, the Arcade calls it in-process, and the CLI calls it directly. That is deliberate: an earlier arrangement had the Arcade carrying its own copy of the orchestrator, it drifted, and it shipped wrong results.

The shared engine gives the surfaces the same decision path. Matching outputs also require the same race inputs, provider, profile and model settings.

## Where the code lives

The SPA is a git submodule at `src/telemetry/`, under `webapp/`: React 19, Vite, TypeScript, Tailwind and ECharts. The backend it talks to is `src/telemetry/backend/`, documented in [Backend API](#/backend-api).

Its build artefact is not committed. CI builds it, and the compose file builds it for a local run.

## The surface it replaced

Streamlit served this role until v2.0.0. That page is kept as a historical record at [Streamlit frontend (legacy)](#/streamlit); the paths it describes no longer exist on `main`.
