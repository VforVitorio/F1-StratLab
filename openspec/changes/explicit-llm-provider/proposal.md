## Why

With no configuration, Arcade and evaluation can select a paid service while other clients assume a local server. #1210 requires an explicit choice.

## What Changes

- Honor disabled inference first, then explicit selection, then persistent configuration.
- Prompt interactive users and report missing configuration before inference elsewhere.
- Keep provider clients isolated. Subscription support and model changes are out of scope.

## Capabilities

### New Capabilities
- `provider-selection`: select an LLM provider explicitly.

### Modified Capabilities
None.

## Impact

CLI, Arcade, agents, evaluation, Telemetry, setup documentation and offline tests.
