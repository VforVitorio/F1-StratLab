# Proposal

## Why

At the start of this change, Telemetry `main` had 260 open Code Scanning alerts, including dependency advisories and CodeQL findings. The distributed Compose configurations also published an unauthenticated backend while the startup guard checked a different host value. Issue #228 still described work that was already implemented, while reachable log and data-path risks remained.

## What Changes

- Make the API's published host interface loopback-only by default in both Compose files. Require a key for explicit non-loopback API exposure, keep the web application loopback-only, and keep any proxy key server-side.
- Contain the season Parquet read under the configured data root and reject links that escape it.
- Sanitize or remove reachable request-controlled values and raw exception details from logs while preserving useful event and error-type context.
- Resolve every open OSV finding through a compatible dependency update or a source-verified, documented dismissal. Dismiss CodeQL findings only when existing controls are demonstrated to cover the source and sink.
- Keep Python 3.11 and 3.12 support, platform-specific PyTorch resolution, existing model behavior, and the current chat/MCP contract.
- Reconcile issue #228 to mark completed phases and close it only after the remaining verified work reaches `main`. Track the Compose regression against the closed #224 security guarantee.

## Capabilities

### New Capabilities

- `telemetry-deployment-security`: Local Compose exposure and authentication behavior.
- `telemetry-safe-diagnostics`: Safe logging for request-controlled values and failures.
- `telemetry-data-path-containment`: Prevent race-data reads outside the configured data root.

### Modified Capabilities

None. The OpenSpec root has no existing registered specs.

## Impact

Affected areas include root and Telemetry Compose files, Telemetry authentication configuration, the Nginx API proxy, Parquet loading, request and exception logging, Python and web lockfiles, Code Scanning alert state, issue #228, and the regression tracking linked to #224. The work spans the F1-StratLab repository and its `src/telemetry` submodule.
