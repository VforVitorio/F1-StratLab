## Why

PITWALL has no completed lap to read at the start. The numeric Arcade tyre code alone cannot distinguish an unknown compound from medium.

## What Changes

- Publish a nullable compound name per driver alongside the existing numeric code.
- Use that name in the DATA tower until the first completed row becomes available.
- Verify radio grouping and review redundant fields before removing any.

## Capabilities

### New Capabilities
- `pitwall-tyres`: first-lap tyre display.

### Modified Capabilities
None.

## Impact

Arcade replay data, tick serialization, the TypeScript bridge and the DATA tower. No strategy, radio timing or chart scale changes.
