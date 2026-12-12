# Proposal

## Why

The supported season for F1 StratLab strategy recommendations is 2025. The public `f1-sim` command currently accepts other years and can run learned models on training data or on seasons whose model support has not been established. The `--no-llm` profile still runs those predictive models, so it must follow the same season boundary.

## What Changes

- Reject every `f1-sim` strategy request whose year is not 2025, before loading race data or initializing the simulator.
- Keep `f1-strat` single-driver and head-to-head launches on 2025.
- Preserve the supported 2025 data-path overrides.
- Leave multi-season telemetry, replay-only surfaces, direct shared-engine research/evaluation, and the Telemetry Manager strategy API outside this change.

## Capabilities

### New Capabilities
- `strategy-cli-season-support`: defines the supported season contract for product strategy CLI launches.

### Modified Capabilities
None.

## Impact

The runtime change is scoped to the public `scripts/f1_sim.py` entry point. Regression coverage belongs in the existing CLI tests, with concise updates to the affected installation and CLI documentation. The protected `scripts/run_simulation_cli.py` and shared `run_lap` inference engine remain untouched.

Related issue: #239.
