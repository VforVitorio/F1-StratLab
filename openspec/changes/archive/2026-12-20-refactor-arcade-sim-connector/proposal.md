## Why

SimConnector handles scheduling, model loading, radio state, inference and publication. Testing a wake rule currently requires replacing much of the connector (#204).

## What Changes

Extract setup, replay context and pure lap policies. Keep the existing connector thread, DTOs and shared inference entry point.

## Capabilities

### New Capabilities
- `arcade-strategy-lifecycle` defines the observable ordering of Arcade strategy work.

## Impact

Arcade strategy internals and tests. No provider, scoring, stream or public API changes.
