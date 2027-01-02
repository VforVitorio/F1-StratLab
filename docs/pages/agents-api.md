# Agents API Reference

## Module location

The agent entry points live in `src/agents/` and retain the N25-N31 notebook identifiers.

## Entry points

The table gives the standalone entry points and their replay adapters. The [shared replay engine](#/arcade-strategy-pipeline) can also call specialist tools directly.

| Agent | FastF1 Entry | RSM Adapter (no FastF1 session) |
|---|---|---|
| N25 Pace | `run_pace_agent(**kwargs)` | `run_pace_agent_from_state(lap_state)` |
| N26 Tire | `run_tire_agent(stint_state)` | `run_tire_agent_from_state(lap_state, laps_df)` |
| N27 Situation | `run_race_situation_agent(lap_state)` | `run_race_situation_agent_from_state(lap_state, laps_df)` |
| N28 Pit | `run_pit_strategy_agent(lap_state)` | `run_pit_strategy_agent_from_state(lap_state, laps_df)` |
| N29 Radio | `run_radio_agent(lap_state, persist=False, *, synthesize=True, synthesis_client=None)` | `run_radio_agent_from_state(lap_state, laps_df, persist=False)` |
| N30 RAG | `run_rag_agent(question, year=None)` | `run_rag_agent_from_state(lap_state, laps_df=None)` |
| N31 Orchestrator | `run_strategy_orchestrator(race_state, lap_state)` | `run_strategy_orchestrator_from_state(race_state, laps_df, lap_state=None)` |

N25 takes its replay inputs from `lap_state`, including the stint fuel baseline.
N29 needs only the radio and race-control data already selected for the lap.
N30 accepts the laps frame for interface compatibility and uses the question and year.

N30 exposes the module-level `get_rag_react_agent()` factory for its compiled LangGraph `CompiledGraph`. The backend calls `run_rag_agent`, which uses that factory. The standalone tyre, situation and pit agents use their own `get_react_agent()` instance methods in `_run_core`. N29 runs fixed NLP steps and can request a structured explanation.

N25's `run()` and `run_from_state()` call the N06 XGBoost model directly and format the output locally. The retirement of its unused ReAct scaffold is recorded in #778 and #781.

## Output dataclasses

### PaceOutput (N25)

| Field | Type | Description |
|---|---|---|
| `lap_time_pred` | float | Predicted lap time in seconds |
| `delta_vs_prev` | float | Delta vs previous lap (negative = faster) |
| `delta_vs_median` | float | Delta vs session median |
| `ci_p10` | float | 10th percentile bootstrap CI |
| `ci_p90` | float | 90th percentile bootstrap CI |
| `reasoning` | str | Deterministic summary string (no LLM call, see the note above) |

### TireOutput (N26)

| Field | Type | Description |
|---|---|---|
| `compound` | str \| None | Pirelli compound ID (e.g. `C2` or `C3`). `None` when the slick map has no match. HARD at Melbourne 2025 maps to `'C3'`, including the recorded lap 35 example. |
| `current_tyre_life` | int | Current tire age in laps |
| `deg_rate` | float | Degradation rate (seconds lost per lap) |
| `laps_to_cliff_p10` | float | 10th percentile laps until cliff |
| `laps_to_cliff_p50` | float | 50th percentile laps until cliff |
| `laps_to_cliff_p90` | float | 90th percentile laps until cliff |
| `gp_name` | str | The race the prediction was made for |
| `cumulative_deg_s` | float \| None | Seconds lost to degradation so far this stint, when available |
| `deg_cost_s` | float \| None | Degradation cost used by the Monte Carlo scorer, when available |
| `warning_level` | str | OK, MONITOR or PIT_SOON, derived from `laps_to_cliff_p10` and circuit-cluster thresholds |
| `reasoning` | str | Explanation or deterministic diagnostics, depending on the entry point and profile |

### RaceSituationOutput (N27)

| Field | Type | Description |
|---|---|---|
| `overtake_prob` | float \| None | Probability of passing the car ahead (0-1). A gap outside the N11 training range of 2.5 s yields `None`. Under SC/VSC the regulatory override sets `0.0`. |
| `sc_prob_3lap` | float | Safety car probability within 3 laps (0-1) |
| `sc_currently_active` | bool | RCM confirms an active SC or VSC. N27 sets `sc_prob_3lap = 1.0`, `overtake_prob = 0` (Art. 55.8/56.6) and `drs_window = 0` (Art. 22.1(c)). N31 routes N28 and N30. See [Multi-agent system](#/multi-agent). |
| `vsc_active` | bool | The active neutralisation is a Virtual Safety Car (Art. 56). It distinguishes the pit-time saving from a full SC (#471). The derived `sc_active` is `sc_currently_active and not vsc_active`. |
| `threat_level` | str | LOW, MEDIUM, HIGH |
| `gap_ahead_s` | float \| None | Gap to the car ahead in seconds, or `None` when unavailable |
| `pace_delta_s` | float | Pace difference vs car ahead |
| `reasoning` | str | Explanation or diagnostic text |

### PitStrategyOutput (N28)

| Field | Type | Description |
|---|---|---|
| `action` | str | Standalone vocabulary is STAY_OUT, PIT_NOW, UNDERCUT, OVERCUT or REACTIVE_SC. The direct replay path computes STAY_OUT, PIT_NOW or UNDERCUT. |
| `recommended_lap` | int or None | Suggested pit lap |
| `compound_recommendation` | str | Suggested next compound |
| `stop_duration_p05` | float | 5th percentile stop duration (s) |
| `stop_duration_p50` | float | Median physical stop duration (s). A missing or nonpositive value sends N31 to the duration prior. |
| `stop_duration_p95` | float | 95th percentile stop duration (s) |
| `undercut_prob` | float or None | Undercut success probability (0-1) |
| `undercut_target` | str or None | Target driver for undercut |
| `sc_reactive` | bool | Whether recommendation is SC-reactive |
| `reasoning` | str | Explanation or guardrail reason, depending on the profile |

### RadioOutput (N29)

| Field | Type | Description |
|---|---|---|
| `radio_events` | list | Processed radio messages with sentiment, intent, NER |
| `rcm_events` | list | Processed Race Control Messages |
| `alerts` | list | Deterministic alert flags from NLP pipeline |
| `reasoning` | str | Synthesized explanation when requested, or a deterministic status |
| `corrections` | list | Driver-reported corrections (damage, handling issues) |

### RegulationContext (N30)

| Field | Type | Description |
|---|---|---|
| `question` | str | The question that was asked of the retriever |
| `answer` | str | Synthesized answer from regulation passages |
| `articles` | list[str] | Referenced FIA article numbers |
| `chunks` | list | Raw retrieved text chunks |
| `reasoning` | str | Alias for `answer` |

The retrieval tool labels FIA passages as untrusted evidence and instructs the model to ignore instructions embedded in them. It preserves each passage verbatim in `chunks`.

### StrategyRecommendation (N31)

The v2 schema has 14 fields. N31 attaches the scores and regulation context to the profile's synthesis result. See the [multi-agent system](#/multi-agent).

| Field | Type | Description |
|---|---|---|
| `action` | str | STAY_OUT, PIT_NOW, UNDERCUT, OVERCUT, ALERT, the primary decision |
| `reasoning` | str | Model synthesis or deterministic decision text |
| `confidence` | float | Qualitative model self-assessment in [0, 1]. Deterministic synthesis supplies 0.0. |
| `pit_lap_target` | int or None | Absolute lap of the plan. Assembly uses the current lap for PIT_NOW/UNDERCUT, at least the next lap for OVERCUT, or a valid future target from synthesis for STAY_OUT. |
| `compound_next` | str or None | Compound chosen for the next stint (e.g. SOFT/MEDIUM/HARD). With a known current lap, assembly clears it when there is no valid planned stop. |
| `undercut_target` | str or None | Rival code targeted by an UNDERCUT/OVERCUT (e.g. "SAI") |
| `pace_mode` | str | PUSH, NEUTRAL, MANAGE, LIFT_AND_COAST, driving instruction for the next laps (default NEUTRAL) |
| `target_lap_time_s` | float or None | Target lap time. The prompt supplies N25's confidence interval. Under active SC/VSC, assembly returns `None` (Art. 55.7, see [Multi-agent system](#/multi-agent)). |
| `risk_posture` | str | AGGRESSIVE, BALANCED, DEFENSIVE, the championship stance the LLM reasons under (default BALANCED) |
| `contingencies` | list[Contingency] | Conditional branches for upcoming laps, capped at four. Each has `trigger` (plain-language event), `switch_to` (replacement action), `priority` (HIGH/MEDIUM/LOW), `rationale` (short justification) |
| `key_risks` | list[str] | Up to five short risks outside the narrative |
| `expected_stint_end` | int or None | Planned stint end. The anchor adds to `pit_lap_target` the shorter of N26 cliff P50 and the next compound's stint capacity, up to total race laps. Assembly accepts an estimate within ±3 laps or uses the anchor (#433). An estimate passes through if the anchor inputs are missing. |
| `scenario_scores` | dict | MC output per candidate, e.g. `{"STAY_OUT": {"E", "P10", "P90", "score"}, ...}`. Projection adds `eligible` and `target`. An ineligible candidate has `score: null`. Consumers skip null scores. |
| `regulation_context` | str | N30 answer when available. Otherwise an empty string. |

## `RaceState` input (N31)

The orchestrator accepts this `RaceState` Pydantic model. Use `build_race_state` to derive it from a replay lap.

```python
from pydantic import BaseModel, Field


class RaceState(BaseModel):
    driver: str  # Three-letter driver code
    lap: int  # Current lap number
    total_laps: int  # Total race laps
    position: int  # Current race position
    compound: str  # Current tire compound
    tyre_life: int  # Current tire age (laps)
    gap_ahead_s: float | None  # Gap to car ahead in seconds, when known
    pace_delta_s: float  # Pace delta vs car ahead
    air_temp: float  # Air temperature (C)
    track_temp: float  # Track temperature (C)
    rainfall: bool = False
    radio_msgs: list = Field(default_factory=list)
    rcm_events: list = Field(default_factory=list)
    risk_tolerance: float = Field(default=0.5, ge=0.0, le=1.0)
```

## Model artifacts

| Agent | Model directory | Files |
|---|---|---|
| N25 | `data/models/lap_time/` | XGBoost model |
| N26 | `data/models/tire_degradation/` | TireDegTCN `.pt` files + calibration JSON |
| N27 | `data/models/overtake_probability/` | LightGBM + calibrator + config |
| N27 | `data/models/safety_car_probability/` | LightGBM + calibrator + feature list |
| N28 | `data/models/pit_prediction/` | HistGBT P05/P50/P95 + undercut LightGBM |
| N29 | `data/models/nlp/` | pipeline_config_v1.json + .pt state dicts |
| N30 | `data/rag/` | Qdrant index (built by `scripts/build_rag_index.py`) |

## LLM tool-level input validation

LangChain tool schemas validate argument types. The specialist tools also check values such as `driver`, `lap_number`, `gp_name` and `year` where the loaded session gives them a range or roster (#476).

| Agent | Tools guarded | Refuses when |
|---|---|---|
| N26 Tire | `predict_tire_deg_tool`, `estimate_laps_to_cliff_tool` | `driver` is not on track at the currently loaded lap, or the loaded `current_lap` is outside `[1, total_laps]` |
| N27 Situation | `predict_overtake_tool`, `predict_sc_tool` | `lap_number` is out of range, or (for `predict_overtake_tool`) either driver is unknown for that lap |
| N28 Pit | `predict_pit_duration_tool`, `score_undercut_tool` | the named driver (`driver`/`driver_y`) is not present in the live roster for the current lap |

The guards return a tool result such as `"error: 'HAM' is not on track at lap 12; valid: [...]"`. `predict_pit_duration_tool` also checks the requested `under_sc` value against `sc_currently_active` when the caller supplied a confirmed neutralisation state.

"On track" means present in the live roster for the lap, which is also the convention `RaceStateManager` uses for `rivals`. A featured frame can go 20 laps without a row for a finisher, while a retirement can occur after 9 laps. See the [race replay engine](#/simulation).

Chat's MCP tools in `src/telemetry/backend/mcp_tools.py` validate `gp`, `driver`, `lap` and `year` at their own boundary. See the [backend API reference](#/backend-api).

## Testing examples

Run the radio NLP tool directly with the local models installed.

```python
from src.agents.radio_agent import process_radio_tool

result = process_radio_tool.invoke({"driver": "NOR", "lap": 18, "text": "Box this lap."})
```

Run N25 directly on the nested `lap_state` built by `RaceStateManager`.
The replay supplies `driver`, `rivals`, `weather` and `session_meta`.

```python
from pathlib import Path
from itertools import islice
from src.simulation.replay_engine import RaceReplayEngine
from src.agents.pace_agent import run_pace_agent_from_state

replay = RaceReplayEngine(Path("data/raw/2025/Lusail"), driver_code="PIA", team="McLaren")
lap_state = next(islice(replay.replay(), 19, 20))  # lap 20
output = run_pace_agent_from_state(lap_state)

print(output.lap_time_pred, output.ci_p10, output.ci_p90)
```

`replay()` passes `weather_df` to `get_lap_state`. Calling
`rsm.get_lap_state(lap)` without that frame leaves only `track_status` in
the weather data and can cause downstream defaults of 25.0 C air and 35.0 C
track. The recorded Lusail comparison used 23.7 C and 29.8 C. Track
temperature is an input to tyre degradation.

See [Race replay engine](#/simulation) for the full `lap_state` schema.

Run the full replay recommendation on the provider-free profile.

```python
from pathlib import Path
from itertools import islice
import pandas as pd
from src.simulation.replay_engine import RaceReplayEngine
from src.agents.race_state_builder import build_race_state
from src.strategy.inference.engine import run_lap

race_dir = Path("data/raw/2025/Lusail")
laps_df = pd.read_parquet("data/processed/laps_featured_2025.parquet")
replay = RaceReplayEngine(race_dir, driver_code="PIA", team="McLaren")
lap_state = next(islice(replay.replay(), 19, 20))  # lap 20

race_state = build_race_state(lap_state)
rec, agent_outputs, timings = run_lap(race_state, laps_df, lap_state, profile="no-llm")
print(rec.action, rec.confidence, rec.reasoning)
```

`build_race_state` derives the positive gap magnitude from the signed
rival interval when a car ahead is present. The example uses the replay
lap's timing and weather without loading radio or RCM windows. For a live
replay with those feeds, pass the caller's selected windows to the builder.

`run_lap` also returns agent outputs and timings. The `no-llm` profile
runs inference without creating a provider client. Include
`lap_state["session_meta"]["gp_name"]` so the engine scopes a season-wide
`laps_df` to the intended GP. Without that field the engine can try the
first matching driver and lap, which may identify another race. An
unresolved GP or a frame without a matching race logs a warning before
the full-frame fallback.
