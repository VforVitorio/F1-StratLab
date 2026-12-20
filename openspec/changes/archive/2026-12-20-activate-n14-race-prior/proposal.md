## Why

The N14 rebuild in #1199 has passed local validation but clean installations still fetch the original model and labels.

## What Changes

Publish four matching artifacts on a separate dataset branch and pin the resulting immutable revision. Check the installed model, calibrator, data and manifest together.

## Capabilities

### New Capabilities
- `n14-artifact-activation` keeps the published N14 bundle consistent.

## Impact

First-party downloads only. Existing caches and the dataset default branch remain intact.
