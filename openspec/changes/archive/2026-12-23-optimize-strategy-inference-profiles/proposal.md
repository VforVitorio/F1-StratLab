## Why

#173 targets repeated model turns, sequential inference and first-use delays. The shared engine reserves fast but currently rejects it.

## What Changes

Separate deterministic tool work from explanations. Keep rich as the provider default, add event-driven fast and preserve offline execution. Make extra concurrency and provider preparation opt-in.

## Capabilities

### New Capabilities

- `strategy-inference-profiles` defines profile selection and per-lap synthesis.
- `strategy-agent-execution` defines direct specialist tools and bounded reasoning.
- `strategy-inference-concurrency` defines safe overlap and fallback.

### Modified Capabilities

- `strategy-startup-prewarm` allows explicitly requested provider preparation.
- `strategy-cli-execution` keeps the default runner and routes new online options through the modular CLI.

## Impact

Shared strategy engine, adapters, modular CLI, Arcade and simulation backend. Preserve scoring, the original CLI runner, offline behavior and default local startup. #174 covers rich cadence and batching separately.
