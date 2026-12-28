# Reduce CI latency without losing signals

## Why

Python 3.12 currently runs a separate CPU installation ahead of the suite. Unrelated Markdown can trigger heavyweight jobs. The UI build and the wheel asset tests live on different runners.

## What Changes

Measure runner costs, overlap independent checks, avoid needless setup and enforce the existing coverage and installation contracts.

## Capabilities

### New Capabilities

- `ci-execution` defines the checks needed for a safe promotion.

## Impact

GitHub Actions, CI guidance and test tooling only. No package or release changes.
