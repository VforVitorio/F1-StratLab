## Why

#174 covers avoidable work in tyre inference, rich Arcade synthesis and the Monte Carlo branch without usable gaps. Fast cadence from #173 makes fresh deterministic decisions between calls. Rich Arcade needs a separate reuse policy.

## What Changes

Reuse identical tyre inputs during one evaluation. Compare batched dropout against the 50-pass scalar baseline before enabling it. Add optional Arcade-only rich synthesis reuse and measure the legacy simulation before changing it.

## Capabilities

### New Capabilities

- `tire-inference` defines feature lifetime and calibrated prediction equivalence.
- `strategy-synthesis-cadence` controls rich Arcade synthesis reuse.
- `monte-carlo-equivalence` preserves simulation results and random draws.

### Modified Capabilities

- `strategy-inference-profiles` allows rich Arcade to opt into event-driven synthesis.

## Impact

N26, the shared engine and Arcade replay. Keep provider defaults, offline gating, model weights, scoring rules and non-Arcade rich cadence unchanged. No release.
