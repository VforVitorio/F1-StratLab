# Proposal

## Why

Arcade reads and repairs a season of laps before loading strategy models. Those stages share no race state. The CLI and Arcade also maintain separate lists of models to load.

## What Changes

- Share local model preparation between Arcade and the modular CLI. Keep NLP lazy in Arcade and load it before the live CLI display.
- Let Arcade prepare the season while the connector loads models. Join before processing radio or making decisions.
- Preserve local race control when audio downloads fail and stop scheduling audio after cancellation.

## Capabilities

### New Capabilities

- `strategy-startup-prewarm` covers profile selection and optional radio resources.

### Modified Capabilities

- `arcade-strategy-lifecycle` covers startup ordering and cancellation.

## Impact

The change affects the Arcade connector, modular CLI worker and radio runner. The standalone PMV, provider selection and decision schema remain unchanged.
