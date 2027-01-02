# How F1 StratLab is wired

A race replay can turn each eligible lap into one strategy recommendation. Four specialists supply the baseline evidence, two more run when their routing rules and profile allow, and N31 returns the decision.

## One lap, end to end

In replay, the caller builds the decision inputs from the lap and passes them to the shared `run_lap` engine.

```mermaid
sequenceDiagram
    autonumber
    participant Engine as RaceReplayEngine
    participant State as RaceStateManager
    participant Caller as Replay caller
    participant Orch as N31 Orchestrator
    participant Subs as Sub-agents (6)
    participant MC as Monte-Carlo sim
    participant LLM as LLM synthesis
    participant UI as Operator surface

    Engine->>State: request lap_state(driver, lap_n)
    State-->>Engine: lap_state
    Engine-->>Caller: yield lap_state
    Caller->>Orch: run_lap(RaceState, laps_df, lap_state)
    Orch->>Subs: four baseline queries and routed N28/N30, subject to profile
    Subs-->>Orch: structured outputs
    Orch->>MC: score eligible candidates on 500 shared draws
    MC-->>Orch: scored outcomes
    alt Profile and cadence call the model
        Orch->>LLM: synthesise recommendation
        LLM-->>Orch: Decision (ACTION · PACE · RISK · Plan)
    else Deterministic decision or reusable rich synthesis
        Orch->>Orch: assemble from fresh scores and profile rules
    end
    Orch-->>Caller: StrategyRecommendation, agent outputs, timings
    Caller-->>UI: publish recommendation in the surface's payload
```

The CLI, Arcade and backend race simulation call the shared engine. The web Strategy tab's single-lap request and the chat strategy tool call the standalone N31 adapter. Arcade publishes snapshots to the two PITWALL windows.

## Where to go next

- Agent routing, Monte Carlo and synthesis in the [multi-agent system](#/multi-agent).
- `RaceReplayEngine`, `RaceStateManager` and the `lap_state` schema in the [simulation engine](#/simulation).
- Input and output types, model artefacts and entry-point signatures in the [agents API reference](#/agents-api).
- FastAPI request contracts and simulation SSE in the [backend API](#/backend-api).
- The retired [Streamlit frontend](#/streamlit).
- Arcade launch instructions and follower windows in the [Arcade quick start](#/arcade-quick-start).

For a file-level index of `src/agents/`, `src/arcade/` and notebooks N06 to N34, see the [F1 StratLab DeepWiki](https://deepwiki.com/VforVitorio/F1-StratLab).

## Key data contracts

### `lap_state`

The replay yields one `lap_state` per selected driver and lap. It carries lap and sector times, tyre compound and age, gap to the leader, signed rival intervals, pit timing flags, weather and session metadata. The driver's `stint_flags` includes stop count and compounds used. The `rival_stop_pending` map records each rival's known or unknown two-compound obligation under Art. 30.5(m). The driver and rival pit-entry flags come from the lap timing rows. Replay callers also track radio and race control for inference.

### `RaceState`

The caller builds this per-lap Pydantic model from the selected driver's context. `RaceState` in `src/agents/strategy_orchestrator.py` carries driver, lap, total laps, position, compound, tyre age, gap and pace delta to the car ahead, weather, radio and RCM windows, and risk tolerance. The specialists use the nested `lap_state` and, where needed, the race laps frame for their features. See the [race replay engine](#/simulation).

### `StrategyRecommendation`

The 14-field recommendation carries the `action`, pit instructions (`pit_lap_target`, `compound_next`, `undercut_target`), driver instructions (`pace_mode`, `target_lap_time_s`, `risk_posture`), planning (`contingencies`, `key_risks`, `expected_stint_end`), `reasoning` and `confidence`. The engine attaches `scenario_scores` and `regulation_context` during assembly. Arcade's `StrategyState` is its replay state container for decisions and other events. See the [agents API reference](#/agents-api) for the recommendation schema.

## How the pieces ship

- R1 ships the headless CLI as a wheel. Install it from a GitHub release with `uv tool install`. The inference path can run on CPU.
- R2 ships the pyglet 2D replay in the same wheel. `f1-arcade` starts the GUI, runs strategy in-process and launches the PITWALL companion.
- R3 pairs FastAPI, including simulation SSE and MCP tools, with the React SPA. The Docker Compose recipe ships the stack and `f1-webapp` launches it.

See [Setup and deployment](#/setup) for the full install matrix per surface and platform.
