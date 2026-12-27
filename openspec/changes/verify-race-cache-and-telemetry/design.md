# Race cache correctness and telemetry latency

## Context

Work in src/arcade/data.py, tests/surfaces/test_arcade_cache_identity.py and src/telemetry/backend/api/v1/endpoints/telemetry.py. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Prevent stale session reuse and reduce repeated telemetry preparation where measured. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. Compare copied Melbourne LAW, BOR, ALO and compound windows against fresh results. Separate Suzuka version drift from identity, source revisions and processing changes. Test mismatched season and round.
2. Sol candidate owns the proposed alternative. Correct only demonstrated invalid hits. Profile /drivers and /telemetry/race-data separately. Trial grouped gap streaks in the submodule only if still costly. Preserve season-wide consumers and existing cache hits.
3. A separate Sol verifier challenges the candidate against the reference. Compare fresh and repeated requests through FastAPI including JSON values, order, nulls, error status, season switches and missing data. Compare grouped results on three GPs with missing intervals and equal times.

## Risks / Trade-offs

Require reproducible invalidation for each confirmed mismatch and faster median real requests before retaining performance edits. Never purge user data. Verify the approved submodule revision separately before any parent pointer update.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
