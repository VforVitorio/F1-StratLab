# Strategy Pipeline, the shared engine

`src/strategy/inference/engine.py::run_lap` is the shared strategy engine for
`f1-strat`, `f1-sim`, Arcade and backend race simulation. The engine supports
`rich`, `fast` and `no-llm`. The single-lap `/recommend` endpoint calls
`run_strategy_orchestrator_from_state` directly.

## Call paths

```mermaid
graph LR
    subgraph cli["CLI"]
        subgraph parent["f1-strat parent"]
            C1["2025 preflight"] -->|validated selection| C2["Worker supervisor"]
        end
        subgraph child["Worker process · one provider mode"]
            C3["Worker loop"] -->|validated arguments| C4["simulate.py · fresh run state"]
        end
        C2 -->|RUN over private pipe| C3
        C3 -->|READY and run replies| C2
        C2 -. eligible startup failure before RUN .-> C5["One-shot f1-sim · PMV or shared runner"]
    end
    subgraph arc["Arcade"]
        A1[SimConnector thread] -->|prepare race| AS[strategy_setup.py]
        A1 -->|collect radio and race control| AC[strategy_context.py]
        A1 -->|check eligibility| AP[strategy_policy.py]
        A1 -->|eligible lap| A2[strategy_pipeline.py]
    end
    subgraph web["Backend API"]
        W1[React SPA] -->|HTTP| W2["/api/v1/strategy/recommend"]
        W4[Simulation API client] -->|POST with SSE response| W3["/api/v1/strategy/simulate"]
    end

    C4 -->|lap inputs| ENG
    C5 -->|lap inputs| ENG
    A2 -->|lap inputs| ENG
    W3 -->|lap inputs| ENG

    ENG["run_lap wrapper<br/>input scoping + profile"]
    W2 -. direct endpoint call .-> N31["Standalone N31 adapter<br/>routing · agents · Monte Carlo · synthesis"]
    ENG -->|rich or fast profile| ONLINE["Shared N31 stages<br/>direct specialists · routing · Monte Carlo · profile-specific synthesis"]
    ENG -->|no-llm profile| OFF["Deterministic agents<br/>Monte Carlo with pit priors · deterministic synthesis"]
    N31 -->|returns| OUT[StrategyRecommendation]
    ONLINE -->|returns| OUT
    OFF -->|returns| OUT
```

The wizard reuses a live worker for the same provider mode and replaces it
on a mode change. The one-shot `f1-sim` fallback is available for eligible
startup failures before `RUN` sending begins. The ChatGPT plan mode has no
one-shot fallback.

The wrapper scopes the laps frame to the GP, applies the decision-lap data
cutoff and accepts caller-owned decision memory. The stateless `/recommend`
handler builds its own `RaceState` and uses the standalone agent adapters.
That path shares N31 routing, scoring and assembly code with the engine.

```
src/strategy/inference/engine.py
    run_lap(race_state, laps_df, lap_state=None, *, profile="rich",
            return_agent_outputs=True, memory=None, rich_interval=None)
        -> tuple[StrategyRecommendation, dict | None, dict[str, float]]
```

- `StrategyRecommendation` carries the 14-field decision.
- `agent_outputs` includes `pace_out`, `tire_out`, `situation_out`, `radio_out`, `pit_out`, `regulation_context`, `rag`, `active`, `guardrail_reason` and `pit_exit`. PITWALL renders cards and charts from these outputs.
- Stage timings are wall-clock seconds per stage. Arcade logs them at DEBUG level.

The result types live in the agent modules. See the [agents API reference](#/agents-api) for the public `*_from_state` adapters.

## Profiles

| profile | what runs | use it for |
|---|---|---|
| `rich` | Direct specialist inference, routed N28/N30, specialist explanations where applicable, N31 synthesis | Default for `run_lap` and Arcade online |
| `fast` | Direct specialist inference and routed N28/N30. Only N31 calls the LLM, on events or at the synthesis interval | Event-driven synthesis |
| `no-llm` | Local N25/N26/N27/N29, routing flags, Monte Carlo with pit priors, deterministic guardrails. N28 and N30 are skipped | Provider-free inference |

All three profiles score each eligible lap they receive on the same default
budget of 500 shared draws. N26 can also use its own 50 dropout samples to
estimate tyre uncertainty. In `fast`, quiet laps use the current Monte Carlo
winner with deterministic guardrails. With caller-owned memory, N31
synthesizes on the first or a nonconsecutive lap, on changes to routing, the
Monte Carlo winner, tyre warnings or neutralisation, on new alerts, or at the
interval set by `F1_STRAT_FAST_INTERVAL` (default 4 laps). A pit winner
without N28 evidence also triggers synthesis. Without memory it synthesizes
on each call.

The shared engine passes a `memory_block` to N31 when the caller provides
history. The argument-forwarding test
`tests/engine/test_engine_threads_every_argument.py` checks which inputs
reach synthesis and assembly.

## The arcade delegates

`src/arcade/strategy_pipeline.py::run_strategy_pipeline` selects the engine
profile through `replay_profile`. Offline mode takes precedence over
`F1_STRAT_PROFILE`, and the online path resolves a launch provider for the
duration of the lap.

```python
profile = replay_profile(no_llm=no_llm)
interval = arcade_interval() if profile == "rich" and memory is not None else None
rich_options = {"rich_interval": interval} if interval is not None else {}
with _lap_provider(provider, no_llm=no_llm):
    rec, agent_outputs, timings = run_lap(
        race_state, laps_df, lap_state, profile=profile, memory=memory, **rich_options
    )
return rec, agent_outputs
```

`memory` is the `DecisionMemory` for this replay. With
`F1_STRAT_RICH_CADENCE=1`, Arcade can reuse a still-valid rich synthesis
between model calls. Set `F1_STRAT_RICH_INTERVAL` to 3, 4 or 5 laps (default
4). Specialist results and scores are fresh on each evaluated lap.

## Why this replaced a duplicate

Arcade delegates to the shared engine after its copy of the orchestrator
drifted and crashed (#166). `src/simulation/race_state_manager.py` supplies
the replay's lap inputs and handles missing values, elapsed-time gaps and
the live roster.

## SimConnector threading

`F1ArcadeView._init_strategy_layer` starts one `SimConnector` thread per replay.
The thread owns playback waits, manual activation and decision memory. Arcade
and PITWALL read snapshots of the same locked `StrategyState`.

1. The connector loads the race via `strategy_setup`, publishes `StartEventDTO`,
   then warms the models and loads optional radio data in that order.
2. `ReplayContext` reads `RadioPipelineRunner` once per lap and updates its
   `RaceControlStateTracker`,
   including laps before the selected range. A Safety Car deployment can
   therefore affect a later lap even when inference skipped the deployment lap.
3. `strategy_policy` checks playback lag and incomplete data. The `no-llm`
   profile also wakes on manual activation, tracked SC/VSC, raw track status
   or an admissible stop on this lap or the next. The next-lap check uses
   lap number and tyre age, without reading the next recorded row.
4. On eligible laps the connector passes the canonical race state, featured
   data, raw lap and decision memory to `run_strategy_pipeline`. Monte Carlo
   needs the raw lap for position projections. A successful call publishes
   one `LapDecisionDTO` and appends it to history under the same lock.

Escape and the window close button both request strategy cancellation,
stop the broadcast and terminate the PITWALL companion.

## Why not SSE from the backend

Arcade runs strategy in-process and publishes to PITWALL over its TCP
broadcast. Phase 3.5 retired its `httpx.stream` consumer of
`GET /api/v1/strategy/simulate/stream` and removed the need to start
`uvicorn` alongside Arcade. API clients can stream a backend simulation
with `POST /api/v1/strategy/simulate`.

## Smoke test

```bash
# CLI path
f1-sim Melbourne VER "Red Bull Racing" --no-llm

# Arcade path
python -m src.arcade.main --viewer --year 2025 --round 3 --driver VER --team "Red Bull Racing" --strategy --no-llm
```

With the required race data and local models installed, both replays should
reach lap 2 without tracebacks. Arcade may skip early strategy decisions
while its offline wake gate is closed.
