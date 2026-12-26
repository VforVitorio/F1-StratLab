# Strategy Pipeline, the shared engine

`src/strategy/inference/engine.py::run_lap` is the shared strategy engine for
`f1-strat`, `f1-sim`, Arcade and backend race simulation. The `rich` profile
routes through N31 synthesis; `no-llm` uses deterministic agents and synthesis.
The single-lap `/recommend` endpoint calls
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
        C2 -. startup failure before RUN .-> C5["f1-sim · PMV runner"]
    end
    subgraph arc["Arcade"]
        A1[SimConnector thread] -->|prepare race| AS[strategy_setup.py]
        A1 -->|collect radio and race control| AC[strategy_context.py]
        A1 -->|check eligibility| AP[strategy_policy.py]
        A1 -->|eligible lap| A2[strategy_pipeline.py]
    end
    subgraph web["Web app"]
        W1[React SPA] -->|HTTP| W2["/api/v1/strategy/recommend"]
        W1 -->|SSE| W3["/api/v1/strategy/simulate"]
    end

    C4 -->|lap inputs| ENG
    C5 -->|lap inputs| ENG
    A2 -->|lap inputs| ENG
    W3 -->|lap inputs| ENG

    ENG["run_lap wrapper<br/>input scoping + profile"]
    W2 -. direct endpoint call .-> N31["N31 orchestrator<br/>routing · agents · Monte Carlo · synthesis"]
    ENG -->|rich profile| N31
    ENG -->|no-llm profile| OFF["Deterministic agents<br/>and synthesis"]
    N31 -->|returns| OUT[StrategyRecommendation]
    OFF -->|returns| OUT
```

The wizard reuses a live worker for the same provider mode and replaces it
on a mode change. The one-shot `f1-sim` fallback is available only on startup
failure before `RUN` sending begins. The parent never replays a dispatched run.

The wrapper applies GP scoping and takes caller-owned decision memory and a
`rich` or `no-llm` profile. The stateless `/recommend` handler builds its own
`RaceState`. Outputs can differ when the wrapper carries race memory or applies
a profile that changes which agents run.

```
src/strategy/inference/engine.py
    run_lap(race_state, laps_df, lap_state=None, *, profile="rich",
            return_agent_outputs=True, memory=None)
        -> tuple[StrategyRecommendation, dict | None, dict[str, float]]
```

- `StrategyRecommendation`, the synthesised decision (14 fields). What the CLI and the web app consume.
- `agent_outputs`, the raw per-sub-agent dataclasses, keyed `pace_out`, `tire_out`, `situation_out`, `radio_out`, `pit_out`, `regulation_context`, `rag`, `active`, `guardrail_reason`. What the arcade dashboard renders its cards and charts from.
- stage timings, per-stage seconds, for the surfaces that show them.

The sub-agents are imported through their public `*_from_state` entry points; the output dataclasses come from `src/agents/strategy_orchestrator.py`. Nothing about them is engine-specific.

## Profiles

| profile | what runs | use it for |
|---|---|---|
| `rich` | always-on agents, routed N28/N30 calls and LLM synthesis | the default; `run_lap` supplies its caller-owned decision memory |
| `no-llm` | skips N28, N30 and LLM synthesis; runs Monte Carlo with the conservative pit prior and applies deterministic guardrails | runs that must not make LLM calls |

Both profiles reuse orchestrator functions, but they do not promise byte-for-byte output parity. `tests/engine/test_engine_threads_every_argument.py` checks argument forwarding, not output equality. The engine's `memory_block` also differs from the stateless `/recommend` path.

## The arcade delegates

`src/arcade/strategy_pipeline.py::run_strategy_pipeline` keeps its public signature so `src/arcade/strategy.py` and the dashboard formatters are untouched. It selects the engine profile from the Arcade mode, then delegates:

```python
profile = "no-llm" if no_llm else "rich"
rec, agent_outputs, _timings = run_lap(
    race_state, laps_df, lap_state, profile=profile, memory=memory
)
return rec, agent_outputs
```

`memory` is the `DecisionMemory` the surface owns. It arrived after this page
was first written and both snippets above used to omit it, which made the
delegate look thinner than it is.


The arcade needs the raw outputs and the CLI does not, but that is a difference in **consumption**, not in pipeline. `run_lap` returns both and each surface takes what it renders.

## Why this replaced a duplicate

This module was a body-copy of the orchestrator, kept in sync by a manual ritual: open both files side by side and transcribe every edit by hand. That ritual was the bug. A copy kept in sync by discipline drifts the first time someone edits one file and not the other, and it did: the two files drifted, and #166 is the crash that followed.

The lesson generalises beyond the arcade, and the strategy engine relearned it the hard way. `src/simulation/race_state_manager.py` had already solved a pile of race-data problems correctly (NaN never becomes a searchable number, gaps come from the elapsed-time column, retired cars fall out on their own). A second implementation was later written alongside it for the API path, and it reproduced every one of those bugs from scratch, silently, for months. Two implementations of the same idea do not stay equal because someone intends them to.

**Before writing a second path that shapes race data, check whether a clean one already exists.** If it does, call it.

## SimConnector threading

`F1ArcadeView._init_strategy_layer` starts one `SimConnector` thread per replay.
The thread owns playback waits, manual activation and decision memory. Arcade
and PITWALL read snapshots of the same locked `StrategyState`.

1. The connector loads the race via `strategy_setup`, publishes `StartEventDTO`,
   then warms the models and loads optional radio data in that order.
2. `ReplayContext` consumes radio and race control messages once per lap,
   including laps before the selected range. A Safety Car deployment can
   therefore affect a later lap even when inference skipped the deployment lap.
3. `strategy_policy` checks playback lag and incomplete data. In deterministic
   mode it also checks whether strategy should wake. The rich profile skips
   this last gate.
4. On eligible laps the connector passes the canonical race state, featured
   data, raw lap and decision memory to `run_strategy_pipeline`. Monte Carlo
   needs the raw lap for position projections. A successful call publishes
   one `LapDecisionDTO` and appends it to history under the same lock.

Escape and the window close button both request strategy cancellation,
stop the broadcast and terminate the PITWALL companion.

## Why not SSE from the backend

The arcade used to subscribe to `GET /api/v1/strategy/simulate/stream`. Phase 3.5 replaced it with the direct in-process loop:

- No extra process. Strategy mode no longer needs `uvicorn` running first.
- No SSE client. The arcade's consumer was a hand-rolled parser over `httpx.stream` with its own reconnect logic. A thread is simpler.
- Standalone. The arcade ships without a FastAPI dependency.

The backend SSE endpoint is still live and smoke-tested; the arcade just does not consume it.

## Smoke test

```bash
# CLI path
f1-sim Melbourne VER "Red Bull Racing" --no-llm

# Arcade path
python -m src.arcade.main --viewer --year 2025 --round 3 --driver VER --team "Red Bull Racing" --strategy
```

Both should reach lap 2 without tracebacks.
