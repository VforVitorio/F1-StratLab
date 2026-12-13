# Proposal

## Why

The protected runner still handles a whole race in one 730-line function. [Issue #235](https://github.com/VforVitorio/F1-StratLab/issues/235) needs a way to exercise those responsibilities independently and check the result against the working prototype (PMV) before anyone considers changing the default.

## What Changes

- Add a runnable, opt-in Python module for one validated strategy simulation. Separate setup, data loading, radio initialization, lap processing, Rich rendering and the final summary.
- Reuse the existing 2025 validation rules and the shared engine delivered in #236. Preserve provider precedence, offline inference, single-driver and head-to-head (H2H) behavior. Give each run its own state.
- Compare both paths on the same local Melbourne 2025 data for NOR, McLaren, laps 5 through 7. Check offline runs and exercise rich synthesis with deterministic doubles. Verify what the terminal displays as well as what the engine returns.
- Keep the PMV and its direct callers in place. Require parity evidence and a separate approval before any change to public routing.

## Capabilities

### New Capabilities

- `strategy-cli-execution` covers explicit invocation of an independent simulation path and its observable compatibility with the PMV across profiles, laps and successive runs.

### Modified Capabilities

None. [Strategy CLI season support](../../specs/strategy-cli-season-support/spec.md) continues to govern validation.

## Impact

The new module and focused helpers belong under `scripts/cli/`. The only proposed extraction from the public wrapper is its existing preflight for reuse. The wrapper still dispatches to `scripts/run_simulation_cli.py`. Tests cover the launcher, both internal measurement scripts and the new path. No dependency, agent, shared engine, package or console script changes are needed.

This covers Phase C of [#232](https://github.com/VforVitorio/F1-StratLab/issues/232). Warm wizard sessions and boot targets belong to #237. Packaging and entry-point migration remain deferred under #238.
