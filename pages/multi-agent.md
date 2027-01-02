# Multi-Agent Strategy Architecture (N25-N31)

Six specialists (N25-N30) supply evidence to the strategy orchestrator (N31). The system takes a per-lap `lap_state` and returns a typed `StrategyRecommendation`.

## Purpose

The pipeline combines model inference, deterministic routing and Monte Carlo scoring. The replay profile determines when a language model explains specialist results or synthesizes the final decision. Some standalone specialist adapters use LangGraph ReAct.

## System overview

```mermaid
graph TD
    RSM[RaceStateManager] -->|lap_state dict| ORCH[Strategy Orchestrator N31]

    subgraph "Layer 1: always-on agents"
        N25[N25 Pace Agent<br/>XGBoost + Bootstrap CI]
        N26[N26 Tire Agent<br/>TireDegTCN + MC Dropout]
        N27[N27 Race Situation Agent<br/>LightGBM Overtake + SC]
        N29[N29 Radio Agent<br/>RoBERTa + SetFit + BERT NER]
    end

    subgraph "Layer 1: conditional agents (MoE routing)"
        N28[N28 Pit Strategy Agent<br/>N15 Quantiles + N16 Undercut]
        N30[N30 RAG Agent<br/>Qdrant + BGE-M3]
    end

    ORCH --> N25
    ORCH --> N26
    ORCH --> N27
    ORCH --> N29

    N26 -->|warning_level == PIT_SOON| N28
    N29 -->|PROBLEM or WARNING alert| N28
    N27 -->|SC probability above 0.30 by default| N30
    N29 -->|WARNING intent or RCM RED_FLAG / TIME_PENALTY alert| N30
    N28 -->|always when N28 active| N30
    N27 -->|sc_currently_active routes regardless of thresholds| N28
    N27 -->|sc_currently_active routes regardless of thresholds| N30

    subgraph "Layer 2: Monte Carlo simulation"
        MC["500 shared draws across up to 4 eligible candidates<br/>N26 cliff / N27 SC / N28 pit and undercut or priors<br/>N25 pace_i draw retained for RNG order, not scored<br/>STAY_OUT / PIT_NOW / UNDERCUT / OVERCUT<br/>score = alpha * E + (1-alpha) * P10"]
    end

    subgraph "Layer 3: synthesis"
        LLM[Provider client with_structured_output<br/>_LLMSynthesis, 12 fields]
        DET[Deterministic synthesis on offline and quiet fast laps]
        REUSE[Still-valid prior rich synthesis, Arcade opt-in]
    end

    N25 -->|pace_i draw only, not scored| MC
    N26 -->|cliff distribution| MC
    N27 -->|SC distribution| MC
    N28 -->|pit and undercut distributions| MC
    MC -->|when profile and cadence call the model| LLM
    MC -->|Monte Carlo winner and guardrails| DET
    MC -->|fresh scores with reusable synthesis| REUSE
    N29 --> LLM
    N30 --> LLM
    LLM -->|N31 adds MC scores + N30 context| REC[StrategyRecommendation, 14 fields]
    DET -->|N31 adds MC scores + available N30 context| REC
    REUSE -->|N31 adds current MC scores + N30 context| REC
```

Each evaluated lap runs N25 Pace, N26 Tire, N27 Race Situation and N29 Radio.
The standalone RSM adapter runs N25 and N27 together, then N26 and N29 in
sequence. The shared online engine uses that schedule by default.
`F1_STRAT_PARALLEL_AGENTS=1` enables four-way scheduling in `fast`. In
`rich`, that opt-in applies to `chatgpt` and standard `openai`. LM Studio
and custom OpenAI endpoints keep the pairwise schedule in `rich`. A lap
that initializes the radio models also keeps the pairwise schedule.

N28 routes on `warning_level == PIT_SOON`, a PROBLEM or WARNING radio alert,
or an active SC or VSC. N30 routes whenever N28 does, when N27's
`sc_prob_3lap` exceeds `CFG.sc_prob_threshold` (0.30 by default), or when
N29 delivers a WARNING intent, RED_FLAG or TIME_PENALTY alert. N29 treats both
RCM events as safety flags and forwards them as alerts. In `no-llm`, N31
reports the routing flags and skips N28 and N30 execution.

The Monte Carlo uses 500 shared draws for eligible candidates from STAY_OUT,
PIT_NOW, UNDERCUT and OVERCUT. N26 cliff, N27 neutralisation and N28 pit and
undercut inputs inform the payoff. The N25 pace draw preserves the seeded RNG
sequence. See [What the Monte Carlo actually scores](#/multi-agent#what-the-monte-carlo-actually-scores).

## Three-window arcade

`python -m src.arcade.main ... --strategy` runs the replay and its strategy
engine in the Arcade process. The two [PITWALL windows](#/pitwall) follow a
shared telemetry stream from a single child process.

```mermaid
graph LR
    subgraph arcade["Arcade process (pyglet)"]
        REPLAY[F1ArcadeView<br/>race replay]
        PIPE[StrategyPipeline<br/>shared run_lap engine]
        STREAM[TelemetryStreamServer<br/>TCP 127.0.0.1:9998]
    end

    subgraph pw["PITWALL subprocess"]
        HOST[PitwallHost<br/>ONE ArcadeStreamClient]
        AGENTS[PITWALL - AGENTS<br/>orchestrator + 6 cards]
        DATA[PITWALL - DATA<br/>tower, bests, traces, race pace]
        HOST -->|poll by seq| AGENTS
        HOST -->|poll by seq| DATA
    end

    REPLAY --> PIPE
    PIPE --> STREAM
    REPLAY --> STREAM
    STREAM -->|TCP broadcast ~10 Hz| HOST
```

`RaceStateManager` supplies the lap snapshot. `TelemetryStreamServer` in
`src/arcade/stream.py` publishes the merged arcade
and strategy snapshot. Arcade starts both follower windows with one
`subprocess.Popen`. The child `PitwallHost` owns one `ArcadeStreamClient`. DATA polls
`get_tick()` and AGENTS polls `get_agents_view()`, which reads through
`get_tick()` independently. A payload can arrive between polls, so the
windows can show different sequence numbers. Closing one leaves the other
subscribed.

`src/arcade/strategy_pipeline.py` delegates to the shared engine
(`src/strategy/inference/engine.py::run_lap`) in the Arcade process.

See [Arcade strategy pipeline](#/arcade-strategy-pipeline) for the shared engine and its profiles, and [PITWALL windows](#/pitwall) for the follower architecture.

## Agent details

### N25: Pace Agent (`pace_agent.py`)

Wraps the N06 XGBoost delta-lap-time model. Returns predicted lap time, delta signals against previous lap and session median, and bootstrap confidence intervals (N=200 draws with 2% Gaussian noise on continuous features).

- Model training and validation use 2023-2024 featured laps. The feature manifest lists 22,106 training rows and 23,256 validation rows. The 2025 season is held out.
- Output: `PaceOutput` (lap_time_pred, delta_vs_prev, delta_vs_median, ci_p10, ci_p90)
- `mean_sector_speed` comes from a circuit-level lookup keyed by GP. See the operating-envelope section under N28.
- N25 invokes XGBoost directly and formats `reasoning` from the model output. See the [agents API reference](#/agents-api).

### N26: Tire Agent (`tire_agent.py`)

N26 estimates the laps remaining before the degradation cliff with the per-compound TireDegTCN models (N09/N10).

- Model: causal TCN per compound with per-compound dropout calibration
- Output: `TireOutput` (laps_to_cliff_p10/p50/p90, warning_level, deg_rate)
- Warning levels are OK, MONITOR and PIT_SOON. N26 derives them from `laps_to_cliff_p10` and circuit-cluster thresholds.

N26 uses 50 dropout predictions by default when the tyre model can evaluate
the stint. On supported CPU models the replay path generates masks in sample
order and evaluates the 50 together. Other cases use the scalar sampler when
dropout is available. The two tyre tools can reuse identical stint features
within one evaluation, while the fresh-tyre reference keeps its own history.
N26 estimates tyre uncertainty from these samples. N31's separate 500-draw
simulation uses the resulting cliff percentiles.

### N27: Race Situation Agent (`race_situation_agent.py`)

Combines N12 (overtake probability via LightGBM) and N14 (safety car probability via LightGBM) into a single threat assessment per lap.

- Models: LightGBM overtake (AUC-PR 0.5491) + LightGBM SC (AUC-PR 0.0723)
- Output: `RaceSituationOutput` (overtake_prob, sc_prob_3lap, threat_level, **sc_currently_active**, **vsc_active**)

#### RCM Safety Car override

N14 forecasts a future Safety Car. N27 uses the lap's `rcm_events` to identify
an active deployment. `SAFETY_CAR_DEPLOYED` or
`VIRTUAL_SAFETY_CAR_DEPLOYED` sets `sc_prob_3lap = 1.0`,
`sc_currently_active = True` and `threat_level = HIGH`. Release events
take priority over deployment. `VIRTUAL_SAFETY_CAR_ENDING` clears the
override on the announcement lap. `SAFETY_CAR_ENDING` and
`SAFETY_CAR_IN_PIT_LANE` keep that lap neutralised. N27 includes an
`[RCM OVERRIDE: ...]` notice in `reasoning` on active laps.

`sc_currently_active` covers both a full Safety Car (Art. 55) and a Virtual
Safety Car (Art. 56). `vsc_active` tells N28 and Monte Carlo which kind is
out, since the pit-time savings differ (#471). The derived `sc_active`
property identifies a full SC with `sc_currently_active and not vsc_active`.

### N28: Pit Strategy Agent (`pit_strategy_agent.py`)

N28 uses N15 for physical stop duration (P05/P50/P95 via HistGBT) and N16
for undercut success probability (LightGBM). It also recommends a compound
and supplies a pit assessment to N31.

- Models: HistGBT quantile pit duration + LightGBM undercut
- Output: `PitStrategyOutput` (action, compound_recommendation, stop_duration_p05/p50/p95, undercut_prob, sc_reactive)
- Routing activates it on PIT_SOON, a PROBLEM or WARNING alert, or `sc_currently_active = True`.

In the shared replay engine, N28 calculates its action and applies guardrails
in Python. A viable undercut can produce UNDERCUT in green-flag running.
Otherwise a cliff P50 of 3 laps or less can produce PIT_NOW. The late-stop
guard checks the P10 cliff estimate. In `rich`, the specialist can add an
explanation to that result. The standalone N28 adapter has its own ReAct path.
N31 uses N28's simulated-stop inputs and chooses the final lap action.

#### Honoring an active Safety Car

An active SC or VSC changes the pit calculation and waives the deterministic
opening-lap and minimum-stint bounds. The standalone N28 prompt names the deployment, for example
`SC STATUS: SAFETY CAR DEPLOYED RIGHT NOW`. A full SC reduces the relative
cost of a stop as the field queues at reduced speed. A VSC has a smaller
pit-time saving. N31 still weighs the cost of giving up track position.

| Fact | Regulation | Value | Where |
|---|---|---|---|
| No overtaking on track | **Art. 55.8** (SC) / **56.6** (VSC) | `overtake_prob = 0` | N27 |
| An SC is deployed | Art. 55.4 | `sc_prob_3lap = 1.0` | N27 |
| DRS unavailable | **Art. 22.1(c)** | `drs_window = 0` | N27, feature build |
| No green-flag lap-time target | **Art. 55.7** | `target_lap_time_s = None` | final assembly |

N12 models racing overtakes. Its inputs describe green-flag pace and DRS,
while SC rules restrict overtaking and compress gaps toward ten car lengths
(Art. 55.7/55.10). The model has no feature for exceptions such as a car
slowing with an obvious problem. N06 also estimates green-flag pace. The
telemetry lacks the FIA ECU minimum time needed for a valid neutralised
lap-time target, so assembly returns `None`.

##### Why the old rail was removed

If the race finishes behind the SC under Art. 55.17, a driver who gives up
track position to pit has no racing laps to recover it. The scorer considers
the stop saving, the rivals a car would rejoin among, the remaining tyre
life and any known mandatory-stop obligation. A deployment makes every
draw neutralised. The legacy scorer applies `SC_PIT_BONUS` for a full SC
or the smaller `VSC_PIT_BONUS`. The projection scorer uses that saving
with its race geometry. Final assembly preserves the synthesis action,
including `STAY_OUT`.

See `tests/mc/test_sc_regulatory_rails.py`.

##### The bounds that stayed, and the test they have to pass

The deterministic guardrails can turn a pit action into `STAY_OUT`. They
block stops before lap 5, in the last 3 laps when cliff P10 is at least 2
laps away, or before the tyre reaches its minimum stint age. An active SC
or VSC suspends the opening-lap and minimum-stint checks. The closing-lap
check still applies. The standalone N28 ReAct prompt describes its own
bounds and exceptions.

The minimum-stint calibration uses a ceiling of 5% vetoed green-flag stints.
The 2026-08-06 report in `documents/eval_reports/stint_lengths.md` counted
1,852 eligible stints across 70 races from 2023-2025. All four minimum-stint
thresholds in that report clear the ceiling. The opening and closing lap
percentages come from the separate 1,900-stop sample documented in
`src/strategy/inference/guard_rails.py`.

| Bound | Was | Vetoed | Now | Vetoes |
|---|---|---|---|---|
| Minimum stint, SOFT | 8 laps | 15.5% | **2** | 3.4% |
| Minimum stint, MEDIUM | 12 laps | 17.0% | **7** | 4.6% |
| Minimum stint, HARD | 15 laps | 12.2% | **8** | 4.9% |
| Minimum stint, wet fallback | 10 laps | 20.0% | **6** | 4.5% |
| No pit before lap 5 | 5 | 2.21% | unchanged | 2.21% |
| No pit in the last 3 laps | 3 | 1.37% | unchanged | 1.37% |

Stops excluded by the bounds are outside the scored sample in the
decision-agreement evaluation. This comparison uses the same product inputs
on both sides and varies the bounds alone.

| decision-agreement tier, the retired six-race 2025 subset, 178 eligible stops | old bounds (8 / 12 / 15, wet 10) | shipped bounds (2 / 7 / 8, wet 6) |
|---|---|---|
| `min_stint` exclusion bucket | 17 stops | **5** |
| scored sample | 54 | **66** |
| exact lap | 25.9% | 21.2% |
| within one lap | 40.7% | 37.9% |
| within two laps | 46.3% | **51.5%** |
| mean signed error | -2.20 laps | -1.97 |

The recalibrated bounds admit 12 more scored stops on this sample. Exact
and within-one agreement fall, while within-two agreement rises and the mean
signed error moves closer to zero. The full-season evaluation in
`documents/eval_reports/decision_modes.md` records 573 eligible stops and
204 scored with the shipped bounds. Agreement is 18.6% exactly, 34.3% within
one lap and 50.0% within two. Mean signed error is -2.21 laps.

The 2026-08-06 measurements use the product's `RaceState` inputs. An input
comparison on the same six races (#829) replaced a fixed 2.0 s gap, a fixed
0.0 s pace delta and a `rainfall` default of `False` that had persisted at
wet Silverstone. Exact agreement went from 31.3% to 21.2%, within-one from
47.8% to 37.9% and within-two from 61.2% to 51.5%. Declines went from 78
stops to 72.

These are deterministic `profile="no-llm"` evaluations of Monte Carlo
and guardrails. The rich path can use N28 and N30 evidence and uses the
12-field synthesis schema for the 14-field recommendation.

##### Operating envelopes: knowing when a model is answering outside what it learned

An `OperatingEnvelope` (`src/strategy/inference/envelope.py`) labels
features outside the model's training range. The check leaves the input
vector and prediction intact and reports missing features separately.

- N15 declares the 50-lap tyre-life ceiling. Its feature builder also clips tyre life before prediction.
- N06 declares eleven ranges measured on its training seasons. The envelope flags out-of-range values for inspection.

The N06 check exposed a substitution in `mean_sector_speed`. Without a
circuit value, the agent used `prev_speed_st`, a speed-trap reading.
The two inputs averaged 256.8 and 303.0 km/h, respectively, in the
comparison. N06 now looks up the circuit value and treats unresolved
circuits as missing.

N04 removes race lap 1 before N06 training. N06 then drops rows without
`LapTime_Delta` or `Prev_LapTime`, which removes the first retained lap
of each stint. `PaceAgent.run_from_state()` can still predict on those
out-of-training states. It uses `MISSING_PREV_LAP_TIME_S` (90.0 seconds)
when the previous lap time is missing.

### N29: Radio Agent (`radio_agent.py`)

N29 classifies the sentiment, intent and named entities in driver radio.
A rule-based parser classifies race-control messages. Radio alerts come
from eligible PROBLEM or WARNING messages, and race-control alerts come
from the parser's configured event flags. The explanation is a separate
output.

- Radio models are RoBERTa-base, SetFit and BERT-large-conll03.
- Output: `RadioOutput` (radio_events, rcm_events, alerts, corrections)

### N30: RAG Agent (`rag_agent.py`)

N30 retrieves FIA Sporting Regulation passages from a local Qdrant index
built by `scripts/build_rag_index.py` with BGE-M3 embeddings. Its
`RegulationContext` carries the answer, articles and source chunks.

The shared replay engine queries for the race season and keeps only passages
from that year. In `rich`, it can summarize them in one model call. In
`fast`, it formats the passages directly. The standalone LangGraph ReAct
adapter can retry an empty scoped search without a year filter.

### N31: Strategy Orchestrator (`strategy_orchestrator.py`)

N31 routes N28 and N30 from the always-on outputs and runs the Monte Carlo
scorer. When the profile calls for model synthesis, the client uses
`with_structured_output` to validate the 12-field `_LLMSynthesis`. N31 attaches
`scenario_scores` and `regulation_context` to produce the 14-field
`StrategyRecommendation`.

- Output: `StrategyRecommendation` (action, reasoning, confidence, scenario_scores, contingencies)
- Action values: STAY_OUT, PIT_NOW, UNDERCUT, OVERCUT, ALERT
- Pace modes: PUSH, NEUTRAL, MANAGE, LIFT_AND_COAST
- Risk levels: AGGRESSIVE, BALANCED, DEFENSIVE

## What the Monte Carlo actually scores

```mermaid
graph TD
    LS[lap_state] --> CTX[race_context_from_lap_state<br/>gp_name, traversal_s, mandatory_stop_pending,<br/>rival_stop_pending per driver]
    LS --> RIV[rivals list]
    RIV --> GATE{any usable gap?}
    GATE -->|no| LEG[legacy path<br/>seconds / 1.5, unchanged<br/>pinned by the strategy goldens]
    GATE -->|yes| STATES[RivalState per car<br/>gap_s, is_pitting, stop_pending]

    subgraph draws["Shared samples, n=500 by default, seed 42"]
        D0[pace_s from N25<br/>drawn first to preserve RNG order]
        D1[cliff_s from N26 percentiles]
        D2[sc_s from N27 probability]
        D3[pit_s from N28 / N15 or duration prior]
        D4[ucut_s from N28 / N16 or probability prior]
    end

    subgraph tables["data/mc_measured_v1.json"]
        T1[undercut_band 4.91 s]
        T2[neutralisation_rate per circuit<br/>floored: an observed zero means<br/>never seen, not impossible]
        T3[clean_air per circuit]
        T4[racing laps by regime<br/>full SC mean 2.61]
    end

    STATES --> ELIG{eligibility}
    T1 --> ELIG
    ELIG -->|"ahead and inside the band<br/>and not already in the pit lane"| UC[UNDERCUT]
    ELIG -->|"ahead and in the pit lane now"| OC[OVERCUT]
    ELIG -->|"no target"| NULL["eligible: false, score: null<br/>never a numeric sentinel"]

    CTX --> CFG[two ProjectionConfigs]
    T2 --> CFG
    T3 --> CFG
    T4 --> CFG
    CFG --> GC[racing config<br/>clean air and in-window SC waiting gain]
    CFG --> NC[neutralised config<br/>clean air and in-window waiting gain zero<br/>the field runs to a delta]

    D1 --> PROJ
    D3 --> PROJ
    STATES --> PROJ[project_positions per candidate<br/>gap_r + delta_r - delta_us,<br/>a crossing is a place]
    GC --> PROJ
    NC --> PROJ

    D2 -->|selects which config each draw uses| PROJ
    PROJ --> PAY[payoff<br/>positions plus a clipped margin tie-break]
    PAY --> LIAB[terminal_liability<br/>when candidate defers a known mandatory stop<br/>discounted by future-neutralisation probability q_f]
    D4 -->|"only on racing draws, Art. 55.8"| PAY

    LIAB --> SCORE["score = alpha·E + (1-alpha)·P10"]
    UC --> SCORE
    OC --> SCORE
    SCORE --> ARG[best_mc_candidate<br/>argmax over scoreable candidates only]
    NULL --> ARG
    LEG --> ARG
    ARG --> OUT[scenario_scores attached to all recommendations<br/>also sent to N31 when it calls the model]
```

Eligibility determines which candidates have a score. Measured tables set
the projection configuration, and the neutralisation draw selects between
racing and neutralised projections. The terminal liability applies to
STAY_OUT when a mandatory stop is known to be pending.

The projection uses a five-lap window capped by race distance. Within it,
payoff is terminal positions gained plus a clipped margin tie-break. With
no finite rival interval, the legacy scorer converts
`time_delta / POS_GAP_S` to position-equivalent units
(`POS_GAP_S = 1.5 s/position`). In both paths the score is
`score = α·E[S] + (1−α)·P10[S]`.

The replay's rival `is_pitting` flag comes from that lap's recorded
`PitInTime`. It can make an ahead rival eligible for an overcut. The
driver's `is_in_lap` and `is_out_lap` come from `PitInTime` and
`PitOutTime`, respectively. These timing observations are distinct from
N28's pit assessment and from the known or unknown
`mandatory_stop_pending` and `rival_stop_pending` values. The PIT EXIT
readout reuses the scoring run's projected pit-loss samples.

Across 70 races, the measured median gap between consecutive cars was
2.23 s while racing and 1.48 s under a Safety Car. A 20 s stop loss can
cost zero places with a 25 s cushion or three with cars at +2, +8 and
+15 s. The per-rival calculation in `src/agents/position_projection.py`
updates each gap with the difference between the two cars' simulated losses.
Each gap crossing zero changes the projected position by one.

The projection charges lane traversal and stop time per car. That lets some
of the loss cancel when a rival also serves a stop. A still-owed two-compound
stop under Art. 30.5(m) (30.5(n) in 2023) is a terminal liability for staying
out, discounted by the chance of a future neutralisation. When the racing
window falls to zero, fresh tyres have no racing laps to earn back the cost
of a stop. That covers the projection case in which the race finishes
behind the SC under Art. 55.17.

An undercut needs a live rival ahead within the measured band who has yet
to enter the pits. An overcut needs an ahead rival with a recorded pit
entry. Ineligible candidates carry `eligible: false` and `score: null`.
The projection reads measured inputs such as traversal and neutralisation
rates from `data/mc_measured_v1.json`. To regenerate the tables, use
`scripts/measure_mc_tables.py`. The scorer also has assumptions, including
the five-lap window, a fallback fresh-tyre gain of 0.25 s/lap, and a
triangular physical-stop prior of 2.2/2.8/3.8 s with a separate 0.5
undercut probability prior when those N28 inputs are missing.

Within the projection window, an overcut delays PIT_NOW by one lap. It
has one less lap on fresh tyres, and it may gain a lap of clear track
or catch a neutralisation before the stop. The clean-air measurement
uses 479 cases where a follower was within two seconds of a driver
who then pitted. The measured gain was +0.77 s/lap at Suzuka, +0.65 at
Monaco and +0.63 at Silverstone. It was −0.015 at Monza and −0.285 at
Spielberg, where losing the tow can cost lap time. Melbourne illustrates
the waiting term with a clean-air estimate of +0.008 s/lap and a larger
expected gain from the chance of a neutralisation.

The table gives the clean-air and waiting terms in seconds for the example
window. The full scorer also accounts for tyre costs and relative positions.

| circuit | clean air | waiting | total |
|---|---|---|---|
| Suzuka | +0.771 | +0.158 | **+0.93** |
| Lusail | +0.646 | +0.214 | +0.86 |
| Melbourne | +0.008 | +0.597 | +0.61 |
| Monza | −0.015 | +0.143 | +0.13 |
| Spielberg | −0.285 | +0.161 | −0.12 |

The scorer tests compare OVERCUT against PIT_NOW in fixed scenarios. The
overcut scores higher at Suzuka and Melbourne and lower at Monza in those
cases. Clear track is priced for the lap that the car ahead boxes. The
projection does not accumulate a dirty-air penalty across the window.

## RSM adapter pattern

The standalone APIs support session-backed inference and replay input.
The RSM adapters take the nested `lap_state` and the laps frame where needed.

```python
run_pace_agent_from_state(lap_state)  # no laps_df, unlike every other adapter
run_tire_agent(stint_state)  # a stint state, not a lap state
run_tire_agent_from_state(lap_state, laps_df)
run_race_situation_agent_from_state(lap_state, laps_df)
run_pit_strategy_agent_from_state(lap_state, laps_df)
run_radio_agent_from_state(lap_state, laps_df, persist=False)
run_rag_agent_from_state(lap_state, laps_df=None)
run_strategy_orchestrator_from_state(race_state, laps_df, lap_state=None)
```

The standalone orchestrator can build a minimal state when called without
`lap_state`. That state has no rival intervals, so Monte Carlo uses
the time-based fallback in position-equivalent units. See the [agents API reference](#/agents-api).

## Decision memory: three surfaces, not five

A replay can pass `DecisionMemory`
(`src/strategy/inference/decision_memory.py`) to N31. The memory block
includes the last action and its duration, recent `pit_lap_target` values
and previous contingencies. The replay caller owns the race history.
The engine also keeps cadence state in that object when the profile uses it.

| Surface | Decision memory | Why |
|---|---|---|
| CLI (`f1-sim`) | yes | owns a race-scoped loop |
| Arcade | yes | owns a race-scoped connector |
| Backend `/simulate` stream, `rich` profile | yes | owns a race-scoped simulator |
| `/recommend` | **no** | stateless per request |
| MCP `strategy` tool, and the webapp Strategy tab | **no** | stateless per request |

The two request-scoped paths have no race loop.
`tests/engine/test_memory_scope_is_deliberate.py` checks that only race
surfaces carry the memory block.

In a recorded test with a client that honoured `temperature=0`, N31 acted
on a prior contingency under the Safety Car on Lusail 2025 lap 42 in 8 of 8
runs with the memory block and 0 of 8 without it (Fisher p=0.000155).
Over a full race the count of distinct contingency triggers fell from
about 27 to 5. On the 41 green-flag laps compared, actions differed on 0
laps. The eight changed decisions did not mention the prior plan in their
`reasoning`. The memory block shows which plan N31 received.

## LLM configuration

Choose the provider separately from the inference profile. An explicit
launch choice takes precedence over `F1_LLM_PROVIDER`. Offline inference
skips provider resolution. In the backend, a simulation request can assert
the configured process provider. A different provider requires restarting
the backend with that setting. For the local plan route use
`F1_LLM_PROVIDER=chatgpt` or the explicit launch option.

| Provider | Client path | Model selection |
|---|---|---|
| `openai` | OpenAI API client | `F1_LLM_MODEL_AGENTS` defaults to `gpt-4.1-mini` for specialists. `F1_LLM_MODEL_ORCHESTRATOR` defaults to `gpt-5.4-mini`. |
| `lmstudio` | OpenAI-compatible client pointed at LM Studio | Same model settings. Set model names that your local server serves. |
| `chatgpt` | Local plan client | Select a model and reasoning effort with `f1-chatgpt`. N31 inherits the specialist settings unless you set separate ones. The web launcher supports this mode on loopback. |

N25 calls XGBoost directly. See [N25: Pace Agent](#/multi-agent#n25-pace-agent-paceagentpy).
The inference profile controls when the selected provider is used.
`rich` can explain specialist results and synthesize the recommendation.
`fast` calls only N31 at its event or interval cadence. `no-llm` uses
local models and deterministic synthesis. Provider and profile selection
leave the default of 500 shared strategy draws in place. See [setup](#/setup)
and the [shared engine profiles](#/arcade-strategy-pipeline#profiles).

## Data flow

```
Replay (CLI / Arcade / backend simulation):
data/raw/2025/<GP>/laps.parquet
  -> RaceReplayEngine -> RaceStateManager.get_lap_state()
  -> lap_state dict + caller RaceState + laps_df
  -> run_lap -> StrategyRecommendation -> caller's output
Single-lap web Strategy request:
web app Strategy tab -> FastAPI /api/v1/strategy/recommend
  -> run_strategy_orchestrator_from_state -> StrategyRecommendation -> JSON response
```

## References

- Heilmeier et al. (2020) ApplSci 10/4229: MC motorsport simulation
- Wang et al. (2024) arXiv:2406.04692: MoA reasoning aggregation
- Liu et al. (2024) arXiv:2402.02392: DeLLMa decision under uncertainty with LLM
