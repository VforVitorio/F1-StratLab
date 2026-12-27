# Backend data access

## Context

Work in src/f1_strat_manager/laps_augment.py, src/telemetry/backend/utils/laps_cache.py and consuming endpoints. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Simplify one demonstrated duplication or blocking boundary at a time. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. Trace year and round from callers through loaders, caches, DataFrames and response encoding. Identify duplicate conversions and blocking calls. Record owners, call sites and real request timings.
2. Sol candidate owns the proposed alternative. Prefer an existing loader or a pure function. Avoid a DAO without distinct storage behavior and a broker without measured delivery needs. Keep submodule and parent edits separate.
3. A separate Sol verifier challenges the candidate against the reference. Replay CLI and HTTP consumers with cold and warm caches, concurrent requests, empty inputs and failures. Compare schemas, status, ordering, null handling, mutation isolation, cancellation and timing.

## Risks / Trade-offs

Require less duplication with unchanged outputs and no reproducible latency or memory regression. Retain the current structure if no concrete simplification survives review.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
