# Backend data access

## Why

Repeated conversions and scattered preparation make race data harder to follow. Large files alone do not justify a rewrite.

## What Changes

- Simplify one demonstrated duplication or blocking boundary at a time.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

None. Existing behavior remains the reference.

### Modified Capabilities

None.

## Impact

src/f1_strat_manager/laps_augment.py, src/telemetry/backend/utils/laps_cache.py and consuming endpoints. No public dependency or API change. This proposal authorizes no release.
