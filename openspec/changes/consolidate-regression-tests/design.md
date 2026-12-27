# Regression suite consolidation

## Context

Work in tests/ and the existing pytest and CI configuration for measurement only. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Consolidate duplicates in small batches with demonstrated fault detection. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. Inventory collected cases, files, lines, duration, skips and unique failure modes by subsystem. Classify duplicates, implementation mocks, vacuous assertions and slow fixtures. Map every removal to a surviving check.
2. Sol candidate owns the proposed alternative. Replace equivalent cases with focused parametrization or real boundary checks. Prove a representative historical fault fails the retained test before deleting redundant coverage. Repeat this phase for each batch.
3. A separate Sol verifier challenges the candidate against the reference. Run the affected real path, check restored code passes, compare baseline and candidate under identical collection flags and execute the full offline suite. Report changed skips, failures, coverage gaps and wall time.

## Risks / Trade-offs

Treat 70% as exploratory. Preserve replay, ML, security, authorization, privacy, packaging and platform contracts. Stop when the next cut loses a failure mode. Never weaken assertions, change production code or hide tests from CI.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
