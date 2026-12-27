# Strategy feature preparation

## Why

Lusail N27 safety-car feature preparation averaged 43.93 ms. Monte Carlo accounted for only 3.57% of the measured lap.

## What Changes

- Reduce repeated historical feature work only if replay decisions stay identical.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

None. Existing behavior remains the reference.

### Modified Capabilities

None.

## Impact

src/agents/race_situation_agent.py, tests/audit/test_race_situation_hardening.py and strategy replay checks. No public dependency or API change. This proposal authorizes no release.
