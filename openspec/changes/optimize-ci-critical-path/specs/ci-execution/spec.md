## ADDED Requirements

### Requirement: Preserve independent checks

The CI workflow SHALL require the relevant interpreter matrix and CPU-only installation before reporting backend success.

#### Scenario: Installation fails
- **WHEN** the installation or an applicable matrix leg fails
- **THEN** the aggregate check fails

#### Scenario: Backend changes
- **WHEN** a backend change lands on main
- **THEN** both supported Python versions execute the selected tests with coverage and enforce collection and execution floors

### Requirement: UI and path coverage

The workflow SHALL validate bundled assets and both windows on UI changes and preserve checks for documentation contracts.

#### Scenario: Missing asset
- **WHEN** a built page references an absent asset
- **THEN** the UI job reports the failure

#### Scenario: Browser failure
- **WHEN** either smoke scenario fails
- **THEN** the smoke step fails even if the other scenario passes
