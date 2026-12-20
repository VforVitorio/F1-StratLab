## Why

Review of #1479 found two shutdown races in #204.

## What Changes

Reject late stream connections and confirm child exit after forced termination.

## Capabilities

### Modified Capabilities
- `arcade-strategy-lifecycle` covers in-flight socket admission and slow companion exit.

## Impact

Arcade teardown only.
