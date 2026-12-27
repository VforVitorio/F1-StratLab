## Why

Starting an optional 3D view currently requires a separate Circuit command. The viewer should be able to opt in when configuring Arcade.

## What Changes

- Add a default-off 3D choice next to the strategy controls and explain unsupported sessions.
- Start one Circuit follower after a successful strategy stream bind. Keep the existing PITWALL process, provider, driver pair and decision cadence.
- Tie the follower's lifetime to the owning replay.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `arcade-strategy-lifecycle` gains an optional read-only 3D process.

## Impact

Arcade launch configuration, local process management, documentation and tests. The external launcher identifies itself to prevent duplicate windows. No model or stream payload changes.
