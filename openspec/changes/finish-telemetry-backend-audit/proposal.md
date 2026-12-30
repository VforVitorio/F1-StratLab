# Proposal

## Why

Telemetry #53 still has gaps in the public API, live streams and shared services. The #58 contracts in dev provide a baseline for verifying the changes before promotion.

## What Changes

- Complete the remaining #54, #56 and #59 work and remove development reload from default startup.
- Keep existing clients usable, preserve strategy decisions and quantify any changes to pace and history costs.

## Capabilities

### New Capabilities
- `telemetry-backend-integration` defines the production API, stream and shared service guarantees.

### Modified Capabilities

None.

## Impact

Telemetry backend, generated web types, dashboard, startup, documentation and tests. The parent records the OpenSpec, API guide and gitlink. No new release or paid inference.
