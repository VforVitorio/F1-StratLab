# Proposal

## Why

The audit reproduced several ways for CI to pass while important tests were skipped or their critical preconditions had not happened. It also found one test that accepts a non-finite provider timeout and a narrow typecheck trigger that runs for unrelated changes.

## What Changes

- Make the test collection guard reject large losses in both collected and executed tests, using the observed CI baseline and legitimate skip count.
- Make import-cost and dependency smoke tests fail on unexpected subprocess or import errors. Gate the import-cost probe only on its known external model metadata and keep network skips limited to documented vocabulary-fetch errors.
- Replace race-dependent sleeps and ineffective assertions in the Arcade streaming tests with observable thread and socket events, preserving the real socket coverage.
- Separate Telemetry source-scoping checks from data-dependent integration tests and assert the behavior of timeout, stop-obligation, pit-lane, and cached-frame values.
- Reject non-finite `F1_LLM_TIMEOUT` values and values outside the supported 0 to 86,400 second range before provider requests.
- Keep Python analysis enabled for every pull request and include the documentation prerender script in CodeQL's JavaScript path filter. Give the path-filter job the read permission its pull-request API call requires.
- Keep Telemetry Python jobs enabled for webapp-only changes until an exclusive webapp run demonstrates a safe saving.

## Capabilities

### New Capabilities

- `telemetry-provider-timeout`: require finite positive request timeouts for Telemetry's LLM provider calls.

### Modified Capabilities

None.

## Impact

The change affects root tests, the root CI and CodeQL workflows, the Telemetry submodule tests and CI workflow, the Telemetry LLM timeout configuration, and the testing guide. It does not change recommendation or race-strategy behavior. No tests will be removed solely because they look redundant. Each change must preserve the production behavior it guards and pass the relevant code path without model API calls.
