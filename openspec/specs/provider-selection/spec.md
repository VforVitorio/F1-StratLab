# provider-selection Specification

## Purpose
Keep LLM use explicit across launchers, strategy agents, evaluation and Telemetry. Preserve deterministic runs without credentials.

## Requirements

### Requirement: Explicit provider resolution
The system SHALL honor no-LLM before an explicit provider, then configured F1_LLM_PROVIDER. Only openai and lmstudio are supported providers. Missing or invalid settings MUST NOT start implicit provider traffic.

#### Scenario: Disabled inference
- **WHEN** no-LLM is selected
- **THEN** no provider is required or invoked

#### Scenario: Explicit override
- **WHEN** a supported launch override conflicts with persistent configuration
- **THEN** the launch override wins for that run

#### Scenario: Persistent selection
- **WHEN** a valid provider is configured in the environment or loaded .env
- **THEN** subsequent launches use it unless explicitly overridden or disabled

#### Scenario: Missing choice
- **WHEN** an LLM operation has no selection
- **THEN** interactive launchers offer a choice and noninteractive callers receive actionable guidance before provider access

#### Scenario: Server isolation
- **WHEN** a simulation requests a different provider from the configured backend
- **THEN** the backend rejects the conflict without switching existing clients
