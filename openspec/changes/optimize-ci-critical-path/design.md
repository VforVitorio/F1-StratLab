# CI decisions

## Context

The last main workflow took 175 seconds including startup. Python 3.12 took 158 seconds and the CPU installation consumed 23 of those seconds.

## Goals / Non-Goals

Reduce elapsed time and avoid unnecessary downloads. Preserve both main interpreters and the test selection, coverage, browser checks and independent installation.

## Decisions

Split the clean install from pytest, retaining a common failing status. Benchmark worker counts and cache restores on GitHub Linux. Keep the fastest repeatable configuration. Check actual dist assets after build. Prefer explicit path exceptions to broad exclusions.

## Risks / Trade-offs

Parallel jobs can cost more runner minutes. Compare wall time separately. Reject changes that hide missing tests or increase flakiness. Revert individual steps if they do not justify their cost.

## Migration Plan

Run candidate jobs on a development PR, remove experimental repetitions before promotion and verify main. No release.
