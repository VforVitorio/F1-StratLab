# Arcade cold loading

## Why

FastF1 spent 66.26 of 78.47 seconds slicing laps in a Lusail trace. Repeated interpolation across the same driver dominates first playback.

## What Changes

- Build lap boundaries once per eligible driver and preserve the original replay.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

- `arcade-replay-fidelity` defines the expected behavior. Build lap boundaries once per eligible driver and preserve the original replay.

### Modified Capabilities

None.

## Impact

src/arcade/data.py, src/arcade/prepare.py and tests/surfaces. No public dependency or API change. This proposal authorizes no release.
