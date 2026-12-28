# Reliable replay and telemetry before the 2025 strategy evaluation

## Why

A future lap can change an earlier recommendation. Replay preparation can also report unchecked files as ready. The evaluation needs reproducible input boundaries and a backend that recovers from missing data.

## What Changes

- Limit tyre and incident observations to the decision cutoff.
- Limit the environment Arcade passes to its optional viewer to desktop startup needs.
- Make offline replay provenance and prefetch status explicit.
- Handle incomplete timing, isolate cached frames and coordinate competing season requests.
- Check visible and accessible pace chart state together and test empty fastest laps against both FastF1 versions.
- Measure replay memory, response encoding and roster latency before accepting optimizations.

## Capabilities

### New Capabilities

- `historical-replay-integrity` covers the decision cutoff, offline cache evidence and telemetry consumers.

### Modified Capabilities

None.

## Impact

The parent project owns inference, Arcade, shared lap augmentation and PITWALL. Telemetry Manager owns the HTTP service, its caches and tests. Preserve the existing CLI, the pinned 2025 assets, simulation counts and interfaces. Review each batch independently before promotion.
