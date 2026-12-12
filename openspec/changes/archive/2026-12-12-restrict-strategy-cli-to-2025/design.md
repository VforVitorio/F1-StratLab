# Design

## Context

The installed f1-sim entry point is scripts.f1_sim:main. Its wrapper parses arguments, validates the requested driver against local race data, and then delegates to the original simulation runner. f1-strat already discovers 2025 races and passes year 2025 for both single-driver and head-to-head runs. The shared run_lap engine also serves evaluation and research callers.

The repository protects scripts/run_simulation_cli.py as the original TFG PMV. This change should not modify that file or add a season guard to the shared inference engine.

## Goals / Non-Goals

**Goals:**
- Reject unsupported years at the public f1-sim boundary before the wrapper imports the data loader, reads race files, or delegates to the runner.
- Verify that the raw race and featured parquet used by the runner are both from 2025 before model or provider initialization.
- Keep the diagnostic within argparse's normal argument-error path, including exit status 2.
- Preserve the default 2025 path and explicit 2025 data-path overrides.
- Keep multi-season telemetry, replay-only use, and direct internal inference available.

**Non-Goals:**
- Restricting the Telemetry Manager strategy API.
- Changing model training or inferring support from the presence of data files.
- Modifying the protected TFG PMV runner or adding a guard to run_lap.
- Adding a configurable supported-season registry for this single fixed product contract.

## Decisions

### Validate at the f1-sim wrapper boundary

After argparse parses the command, reject any year other than 2025 before importing scripts.cli.pickers or calling its race-data loader. Keep the validation independent of the --no-llm flag because that profile still executes predictive models. The existing argparse error mechanism supplies the expected status and keeps help/version behavior in argparse.

Update the --year help text and rejection message to say that strategy CLI inference currently supports 2025 only. Keep the selected season's existing data-path overrides intact.

### Verify the data passed to the runner

Require the Grand Prix argument to be a single folder name. Resolve the default paths through the data cache and pass the same paths used by preflight to the runner. Overrides are valid when the selected files establish the season, regardless of their filenames or parent directories.

Read the year from the raw race's `metadata.json` and project only the `Year` column from the featured parquet. All rows must declare 2025, and the column must contain at least one row. Missing or invalid season evidence produces an argument error. Directory names and the replay engine's fallback year cannot establish the season.

Run first-time asset setup in the wrapper when enabled. Setup can replace a parquet that preflight already checked, so verify the resulting files before importing the runner. The runner receives the verified paths and skips its own setup pass.

### Leave the shared engine and legacy runner unchanged

f1-strat already passes 2025 for both launch modes. Add regression coverage for those arguments rather than adding a second guard there. Leave the protected scripts/run_simulation_cli.py and shared run_lap unchanged so internal evaluation and research callers retain their season scope.

### Avoid a new season configuration layer

The supported strategy season is a fixed product boundary, not a user-selectable setting. A one-place CLI guard is easier to audit than choices spread across data loaders, providers, agents, or the inference engine.

## Risks / Trade-offs

- Unsupported historical f1-sim requests will stop instead of producing recommendations. The message must distinguish unsupported strategy inference from available telemetry or replay data.
- A direct invocation of the protected low-level runner is not covered by this public f1-sim contract. Keep that boundary explicit in relevant CLI documentation.
- Real 2025 verification depends on already available data and model artifacts. Use existing local caches and disable first-run downloads; report an environment limitation instead of downloading large assets automatically.

## Migration Plan

No data migration or model change is needed. Users who need historical seasons can continue to use telemetry-only and replay-only surfaces. Rollback is limited to reverting the f1-sim guard and its documentation/tests.
