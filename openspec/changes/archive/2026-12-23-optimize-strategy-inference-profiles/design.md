## Context

The same run_lap function serves three surfaces. Pace already runs locally. Tire, situation, pit and regulation retrieval currently rely on model-directed tool choice. Radio has separate numeric and narrative stages.

## Goals / Non-Goals

Compute every eligible lap. Separate profile choice from provider selection. Preserve output types, limits on targets and stint ends, regulation evidence, deterministic alerts and season isolation. Do not change scoring, train models, publish a release or make paid calls.

## Decisions

Execute known tools directly. Rich allows at most one structured explanation per activated specialist and a separate N31 synthesis. Fast computes specialist data without provider turns. Trigger N31 on an initial or discontinuous lap, material events and a bounded quiet interval. Keep cadence state per simulation. Quiet laps must reflect current scores and safety rules.

Use an opt-in bounded pool with named results and serial fallback for unsupported configurations. Protect shared model mutation and random state. Keep warmup local by default. Explicit extended warmup reports component failures, bounds the provider probe and avoids paid work offline.

## Risks / Trade-offs

Explanation text can change. Compare numerical outputs, routing, recommendations and call counts with offline controls and a local provider double. Do not infer cloud speedups from stub timings. Keep a safe fallback when provider concurrency is unknown. The telemetry submodule must remain runnable with the previous engine during rollout.

## Replay measurements

Norris, Lusail 2025, lap 20. The Safety Car case injects a deployment into that lap. The local HTTP double waits 40 ms per request and returns a scripted final decision. Each row has one cold lap and three warm repetitions, with imports and input preparation excluded.

| Profile and condition | Requests per lap | Cold seconds | Median warm seconds |
|---|---:|---:|---:|
| Previous rich, green | 6 | 1.624 | 0.439 |
| Direct rich, green | 4 | 0.955 | 0.387 |
| Previous rich, Safety Car | 10 | 11.402 | 0.790 |
| Direct rich, Safety Car | 6 | 11.680 | 0.585 |
| Fast first decision, green | 1 | 1.395 | 0.262 |
| Fast first decision, Safety Car | 1 | 11.359 | 0.355 |

The original double asked each reasoning agent for one tool. Additional direct evidence changed the Safety Car scores. Repeating the original path with matched tool requests reproduced the four Monte Carlo scores in both conditions. This does not establish language quality or universal decision parity.

With shared race history, Melbourne laps 18 to 22 triggered N31 on 18 and 22 across CLI, Arcade and backend. All five laps computed fresh results. Offline replay constructed no provider clients. Optional rich preparation took 7.986 seconds before a 3.574 second first Safety Car lap. Fast preparation took 11.408 seconds before a 3.474 second lap. Preparation can shift the wait earlier without reducing total latency.

## Adversarial checks

- A repeated Safety Car or Virtual Safety Car announcement did not retrigger N31 on laps 13 through 15 after deployment on lap 12. The next quiet-interval call occurred on lap 16.
- When the pit specialist proposed stopping on laps 32 and 34 but the final action was to stay out, the displayed recommendation no longer inherited a current-lap stop or rival.
- Local provider requests remained serialized through conditional agents, final synthesis and compute warmup.
- The readiness probe rejected an HTTP 200 response with an error body, an empty choice list or an empty object.

The source distribution and clean installed wheel served both PITWALL pages and six assets. The installed fast replay completed five laps with two local synthesis calls. The installed no-LLM command completed lap 20. The temporary environment was removed after verification.
