# Regression suite decisions

## Context

The initial mounted suites selected 2,607 parent Python cases, 406 Telemetry Python cases and 219 webapp cases. The PITWALL browser checks covered 168 AGENTS and 402 DATA assertions.

## Goals / Non-Goals

Reduce setup cost and repeated checks while keeping independent failure modes observable. Do not remove coverage by a numerical quota or exclude slow tests from CI.

## Decisions

- Share expensive interpreter initialization only when a fresh scope and alternate ordering preserve isolation.
- Verify provider limits through actual loopback traffic, including exact tool dispatch counts and both streaming modes.
- Run browser-independent cases without a DOM where compatible. Benchmark Bun against Node with the same test selection. Keep the existing fallback for unsupported runtimes.
- Wait on observable state in browser scenarios. Keep real timing boundaries where duration is the behavior.

## Risks / Trade-offs

Fast teardown can hide unfinished requests. Require bounded thread exit. Grouped cases need labeled failures. Verify that deleted cases have survivors, that injected faults still fail and that both standalone and mounted configurations work.
