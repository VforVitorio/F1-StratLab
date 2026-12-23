## Why

The installed CLI misses the configured N15 table. Melbourne uses the 20 second fallback instead of 15.74045 seconds.

## What Changes

Resolve the traversal table through the configured data root. Record the same input in offline baseline evidence.

## Capabilities

### New Capabilities

- `pit-traversal` keeps circuit traversal inputs consistent across installation modes.

## Impact

Only the projection lookup and its offline verification change. Measured Monte Carlo tables and scoring remain separate.
