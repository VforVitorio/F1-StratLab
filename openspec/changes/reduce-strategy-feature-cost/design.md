# Strategy feature preparation

## Context

Work in src/agents/race_situation_agent.py, tests/audit/test_race_situation_hardening.py and strategy replay checks. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Reduce repeated historical feature work only if replay decisions stay identical. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. Replay NOR at Lusail without models that call external services. Capture eligible lap inputs, safety-car features, scores, decisions, seeded draw order and per-stage durations. Check state reset across sessions.
2. Sol candidate owns the proposed alternative. Require specific approval before touching src/agents. Reuse causal aggregates only within a session. Rebuild on seek, correction or restart. Do not expose future laps.
3. A separate Sol verifier challenges the candidate against the reference. Compare sequential and out-of-order replays including repeated and skipped laps, retirements and safety cars. Perturb future rows and prove past features remain identical. Verify specialist outputs, orchestrator inputs and exactly one decision per eligible lap.

## Risks / Trade-offs

Keep 500 common Monte Carlo draws, PCG64 seed and consumption order including discarded draws, and separate 50 N26 dropout samples. Require identical seeded results and lower median full-lap time across repeated offline runs.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
