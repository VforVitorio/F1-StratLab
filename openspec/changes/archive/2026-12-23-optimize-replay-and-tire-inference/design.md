## Context

N26 builds features and tensors for degradation, cliff uncertainty and a fresh-tyre reference. The reference can require different rows. Model dropout and simulation draws have separate reproducibility constraints.

## Goals / Non-Goals

Reduce redundant work without changing calibration, warning levels or decisions. Never skip specialist inference or Monte Carlo on an eligible rich lap. No retraining, paid model calls or release.

## Decisions

Keep feature reuse local to a single invocation. Treat the scalar 50-pass path as the reference. Compare batches of 5, 10, 25 and 50 at fixed seeds. Preserve draw order and restore PyTorch state. Retain the scalar path if equivalence fails.

Opt in only for rich Arcade with per-replay memory. Evaluate intervals 3, 4 and 5 against replay signals. Reassemble a valid cached synthesis with fresh scores and current guards. Discard it on discontinuity or when a decision depends on stale evidence. Preserve the existing fast policy and default every-lap rich synthesis.

## Risks / Trade-offs

A seed alone does not ensure the same dropout masks when changing the shape or order of tensor operations. Set the acceptance thresholds from the scalar baseline before batching. Replay with a scripted provider tests control flow, not prose quality. Retain scalar Monte Carlo if its fallback accounts for less than 1% of measured inference time.

## Pre-implementation acceptance

Scalar N26 at d7a6c155 produced identical public outputs across 12 repeats per case with seed 42, 50 draws and two CPU threads. The eight 2025 cases cover C1 through C6 and all three warning bands. Use zero absolute tolerance for published P10, P50, P90, all other TireOutput fields and warning bands. Seeds 0 through 9 are sensitivity checks, not permission to move the thresholds. Verify the same decisions and published scenario scores on fixed replays. If plain batching alters dropout draws, preserve original masks or retain the scalar reference.

## Results for tyre inference and fallback scoring

On Windows with Python 3.11 and two CPU threads, each version ran 12 measured calls per case after warmup. The paired run used identical data and model files. It excludes model loading and network time.

| N26 metric | Original scalar | Shared inputs and batch of 50 |
|---|---:|---:|
| Median across 96 calls | 72.46 ms | 26.78 ms |
| 95th percentile | 86.84 ms | 36.57 ms |
| Peak process working set | 698 MiB | 696 MiB |

The eight cases were Norris at Lusail laps 12 and 30, Barcelona 12 and 20, Monza 28, Monaco 12, Suzuka 53 and Hulkenberg at Monaco 76 in 2025. All 88 public outputs matched over seeds 42 and 0 through 9. Native batching alone changed the dropout draws. The selected path uses a private CPU generator in the original sample order. Floating-point kernels can still round differently. In 60 independent checks the largest internal difference was below 0.000001 seconds. Published quantiles, warnings and strategy scores matched.

The 500-draw strategy evaluator remains unchanged. Melbourne, Monaco, Budapest, Spa, Zandvoort and Sao Paulo provided 392 replay laps. All 385 eligible laps used position projection. The gapless fallback took 3.33 ms at the median when forced, but accounted for zero observed time in those six races. Keep its scalar implementation and pace draw.

After feature reuse, the median of case medians for scalar execution was 62.851 ms. Batches of 5, 10, 25 and 50 took 31.447, 26.865, 24.372 and 24.165 ms respectively. All four candidates matched the 88 public outputs. The batch of 50 uses one forward for the configured sample count. Unsupported models retain scalar execution.

## Rich Arcade replay

The optional setting applies to Arcade only. Every eligible lap still runs specialist inference, computes 500 draws shared across the four strategies and publishes one recommendation. Only a previous stay-out synthesis that agrees with the current Monte Carlo winner is reusable. Every nonempty alert triggers a fresh N31 request. A new session, discontinuity, changed race signals or invalid target also forces a fresh request. Reused laps show the original explanation lap in PITWALL. They do not issue new contingencies or count as new model calls in decision memory.

| Norris 2025 | Eligible laps | Interval 3 | Interval 4 | Interval 5 |
|---|---:|---:|---:|---:|
| Lusail | 57 | 43 | 41 | 40 |
| Melbourne | 53 | 35 | 33 | 33 |
| Suzuka | 53 | 29 | 27 | 25 |
| Total N31 requests | 163 | 107 | 101 | 98 |

The interval sweep replayed the same recorded signals and verified the four-lap result against live dispatch. Four keeps an explanation for at most three additional laps. Extending the interval to five saved only three more calls across all races. With cadence enabled at four, specialist requests stayed at 525 and total requests fell from 688 to 626.

The HTTP double returned a fixed stay-out synthesis. Real replay inputs, local models and Monte Carlo produced identical scores, winners, warning bands and routing before and after the change on all 163 laps. This verifies computation and dispatch, not how a live model would have answered on a skipped call. Independent offline checks covered 17 more laps including decisions other than staying out. A nine-lap backend simulation returned identical lap payloads.

## Review

The final review replayed a stop beyond the projected tyre life and checked that a new synthesis was requested. A contingency issued on lap 10 remained on that original decision. Reused laps 11 to 13 did not repeat it, and lap 14 received one previous N31 call in its history.
