## Why

N13 uses just the first retained row of each prior race for the N14 prior (#1199).

## What Changes

Use the fraction of earlier races in the same cluster with any positive five-lap label. Keep the 0.15 cold prior, the three-lap prediction target, the published hyperparameters and the existing feature name. Build aligned artifacts in a fresh staging directory. Evaluate on 2025 without fitting on it.

## Capabilities

### New Capabilities
- `safety-car-prior` improves N14 artifact preparation and evaluation. No notebook edits or replacement of existing installations..

## Impact

N14 artifact preparation and evaluation. No notebook edits or replacement of existing installations.
