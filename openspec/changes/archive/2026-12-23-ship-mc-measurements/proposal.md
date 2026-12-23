## Why

An installed wheel omits the committed Monte Carlo measurements. Melbourne then uses a pooled neutralisation rate of 0.0179 even when the configured root contains the measured value 0.0746.

## What Changes

Ship the reviewed JSON, prefer the selected data root and share the lookup between projections and evaluation reports.

## Capabilities

### New Capabilities

- `mc-measurements` provides consistent measurements across source and installed runs.

## Impact

Scores may change in installed runs that previously used constants. No formula, model, radio or pit traversal changes.
