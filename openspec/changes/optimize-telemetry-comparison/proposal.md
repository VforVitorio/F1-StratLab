# Proposal

## Why

[Telemetry #137](https://github.com/VforVitorio/F1_Telemetry_Manager/issues/137) concerns two waits. Opening a chart downloads a large shared script. Pressing Compare can still trigger a cold FastF1 parse when the driver list came from the index. The fallback driver lookup may already have loaded that session.

## What Changes

- Measure the two costs independently. The coordinator will retain only changes that improve the measured path and preserve other routes.
- Have one Sol worker evaluate selective ECharts registration and another trace the session cache and test a bounded warmup on explicit driver selection.
- Keep the existing Compare action, deep links, replay clock and results. Record a decision to retain current behavior when an experiment fails.

## Capabilities

### New Capabilities
- `telemetry-comparison-performance` covers chart delivery and optional session preparation before comparison.

### Modified Capabilities

None.

## Impact

Telemetry webapp, existing telemetry endpoints as measurement targets, and the parent submodule pin if Telemetry changes. No new dependency, API contract, model request, 3D feature or change to strategy. Implementation awaits approval.
