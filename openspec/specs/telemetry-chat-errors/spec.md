# telemetry-chat-errors Specification

## Purpose
Keep private provider diagnostics out of chat responses while preserving setup instructions.

## Requirements

### Requirement: Safe provider configuration failures
Chat endpoints SHALL return fixed public provider guidance without including exception text.

#### Scenario: Provider is unavailable before sending JSON
- **WHEN** model discovery, a message or a tool message raises a provider configuration error
- **THEN** the endpoint returns HTTP 503 with the public guidance

#### Scenario: Provider configuration fails during streaming
- **WHEN** a provider configuration error occurs inside a response stream
- **THEN** plain text reports the public guidance and tool streams send it in the token and final error events
- **AND** neither stream includes private exception text
