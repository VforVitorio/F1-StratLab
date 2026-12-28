# Regression audit decisions

## Context

The reviewed sources on the two default branches contain 70,224 lines. The mounted Python selections ran 2,606 and 388 cases. Vitest ran 213. PITWALL exercised 570 checks.

## Goals / Non-Goals

Reduce redundant cases and real runtime while retaining distinct regression signals. Avoid target deletion ratios and changes to production code.

## Decisions

Use the behavior and triggering input as the comparison unit. A fast check that runs without models cannot be replaced by a case that skips without them. Keep separate interfaces where a conversion can fail independently. Preserve subprocesses for import, environment, packaging and process exit contracts. Test isolated computations directly where process isolation adds no protection.

## Risks / Trade-offs

Consolidation can hide lost assertions and fixture leaks. Record each survivor, perturb the promised behavior and compare default, isolated and reordered runs where applicable. Compare CI steps and local timings separately.
