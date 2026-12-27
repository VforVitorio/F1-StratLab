# Regression suite consolidation

## Why

Raw test count obscures which failures the suite actually detects. Deleting cases by quota could remove the only protection for rare regressions.

## What Changes

- Consolidate duplicates in small batches with demonstrated fault detection.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

None. Existing behavior remains the reference.

### Modified Capabilities

None.

## Impact

tests/ and the existing pytest and CI configuration for measurement only. No public dependency or API change. This proposal authorizes no release.
