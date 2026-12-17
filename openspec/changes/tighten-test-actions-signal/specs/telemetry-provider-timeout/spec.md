# telemetry-provider-timeout Specification

## Purpose

Keep Telemetry provider requests bounded by accepting only finite timeouts greater than 0 and at most 86,400 seconds.

## ADDED Requirements

### Requirement: Provider timeouts are finite and bounded

The service MUST use a finite timeout greater than 0 and at most 86,400 seconds for every provider request. `F1_LLM_TIMEOUT` configures normal and streaming chat-completion requests. Model-discovery and health-check requests retain their fixed five-second timeout. If `F1_LLM_TIMEOUT` is set outside that range or to a non-finite value, configuration loading MUST fail before any provider request is made.

#### Scenario: Valid override is used

- **WHEN** `F1_LLM_TIMEOUT` contains a finite number greater than 0 and at most 86,400
- **THEN** normal and streaming chat-completion requests use that timeout

#### Scenario: Invalid override is rejected

- **WHEN** `F1_LLM_TIMEOUT` contains `NaN`, positive or negative infinity, zero, a negative number, or a value above 86,400
- **THEN** configuration loading raises a clear `ValueError`
- **AND** no provider request is attempted

#### Scenario: Provider default is valid

- **WHEN** `F1_LLM_TIMEOUT` is unset
- **THEN** the selected provider's default timeout is finite, positive, and at most 86,400 seconds
