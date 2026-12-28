# Regression suite maintenance

## Why

Repeated Python startup, idle HTTP server shutdown and browser setup dominate several regression checks. Tests that only observe the same effect twice obscure the behavior under test.

## What Changes

Inventory both repositories by subsystem. Compare the cost of isolated processes, loopback fixtures, DOM setup and browser transitions. Consolidate only checks whose fault detection can be demonstrated in a surviving test. Keep production behavior unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

Python tests, Telemetry webapp tooling and PITWALL checks. No change to inference, model assets, replay data or API contracts.
