# Optional native acceleration

## Context

Work in src/arcade/data.py for profiling only and local experimental benchmarks. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Decide whether any remaining CPU cost justifies an isolated native experiment. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. After all prior work, profile the remaining real wall time. Bound potential savings by the measured CPU fraction. Record a minimum worthwhile end-to-end gain before any trial. Default to stopping if no meaningful candidate remains.
2. Sol candidate owns the proposed alternative. Only after a positive phase 1 verdict, use a separate experimental branch to compare optimized Python and NumPy against a small Rust Anything assisted Rust or C++ prototype. Review tool provenance and privacy before use. Keep recordings private and measure conversion, allocation and startup.
3. For a no-go verify the bound alone. For an approved trial a separate Sol verifier challenges the candidate against the reference. Replay real arrays including ties, clipping, non-contiguous inputs, empty values and precision boundaries. Compare complete outputs bytewise and run isolated end-to-end trials with and without acceleration.

## Risks / Trade-offs

A reviewed no-go excludes all native implementation. Phase 2 then records the decision only. Never mandate a compiler or change public installation. Any shipping decision needs a separate approved spec with wheels, platform matrix, Python fallback and rollback.

## Outcome

Keep the Python and NumPy implementation. Before profiling, we set a minimum 10% median reduction in cold `prepare_race` time across Qatar, Melbourne and Suzuka 2025, including startup and conversion costs.

With FastF1 data available locally and the Arcade cache empty, the measured array and conversion work accounted for an estimated 9.22% median even if these operations took zero time. This estimate combines disjoint profiled spans with separate uninstrumented runs. It is sensitive to host load. The earlier nearest-sample benchmark alone would save about 1.17% against these runs.

Most of the remaining time went to FastF1 loading and channel merges. Revisit native code if profiling identifies a portable operation with enough end-to-end impact. No new Rust or C++ prototype, compiler requirement or packaging change resulted from this evaluation.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
