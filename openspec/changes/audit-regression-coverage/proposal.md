# Audit regression coverage by behavior

## Why

The first pass reduced startup work but left the parent CI test step at 113 seconds versus 114. A test count alone does not distinguish duplicated checks from distinct failure modes.

## What Changes

Review 200 parent Python files, 33 Telemetry Python files, 30 Vitest files and two PITWALL scripts. Identify which observable failure each protects and where a second check would fail for the same reason. Remove redundant setup and cases, refactor long scenarios and measure the remaining cost.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

Tests and their helpers in both repositories. Preserve public behavior, CI selection, real provider boundaries, race cutoffs and stochastic budgets.
