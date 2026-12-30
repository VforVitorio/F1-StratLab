# Proposal

## Why

F1-StratLab #1407 needs a repeatable way to catch visual regressions across the Telemetry React app. The QA audit records 37 states. Six surviving Streamlit landing images support manual comparison only.

## What Changes

- Reconstruct the catalog with explicit provenance and capture each state against deterministic local responses.
- Review React baselines, prove stability and defect detection, then enable comparison in Telemetry webapp CI.
- The coordinator limits work to test tooling. Sol Surface checks navigation and fixture contracts independently of Sol Runner's browser reproducibility check. Confirm worker availability and Standard speed before delegation.

## Capabilities

### New Capabilities

- `telemetry-visual-regression` defines catalog coverage, reproducibility and baseline review for the SPA.

### Modified Capabilities

None.

## Impact

Telemetry owns the Playwright development dependency, lockfile, fixtures, snapshots and webapp workflow. Parent OpenSpec records the plan. Desktop PITWALL, product behavior, API contracts and historical images stay unchanged.
