# Proposal

## Why

Chat handlers echo provider configuration exceptions. A future change to an exception message could expose internal diagnostics.

## What Changes

Use the existing public configuration guidance for JSON, text and event streams.

## Capabilities

### New Capabilities

- `telemetry-chat-errors` defines safe provider configuration failures.

### Modified Capabilities

None.

## Impact

The telemetry submodule owns the endpoints. Existing response formats and status codes remain unchanged.
