## Context

The public SimConnector starts a background thread. Arcade reads StrategyState and controls playback independently. The engine already owns inference and the canonical builder owns race state.

## Goals / Non-Goals

Preserve output and timing gates. Keep model preparation sequential. Warmup optimization belongs to #176. Do not edit protected agents or the simulator.

## Decisions

- Keep waits, events, provider resolution, decision memory and locked publication on SimConnector. Publish start before model warmup and radio setup.
- Move race paths, lap loading, model warmup and optional radio loading into strategy_setup.
- A replay-scoped context owns the radio runner and Safety Car tracker. Collect once per relevant lap, including pre-range and skipped laps. Pass the result to the common race-state builder explicitly. Retire the unused previous-lap argument and private scratch key.
- Pure functions in strategy_policy check data, staleness and wake conditions. Only the connector may wait or read shared state.

## Risks / Trade-offs

Preserve exception boundaries, cancellation during waits, the one-lap stale tolerance and manual activation on the held lap. Compare deterministic outputs on five races and test rich routing with local doubles.
