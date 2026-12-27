# Race cache correctness and telemetry latency

## Why

Older Melbourne cache entries differed from both fresh runs. The first telemetry request also prepared an entire season in 3.88 seconds.

## What Changes

- Prevent stale session reuse and reduce repeated telemetry preparation where measured.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

- `race-cache-validity` defines the expected behavior. Prevent stale session reuse and reduce repeated telemetry preparation where measured.

### Modified Capabilities

None.

## Impact

src/arcade/data.py, tests/surfaces/test_arcade_cache_identity.py and src/telemetry/backend/api/v1/endpoints/telemetry.py. No public dependency or API change. This proposal authorizes no release.
