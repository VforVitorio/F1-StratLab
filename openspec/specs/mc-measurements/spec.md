# mc-measurements Specification

## Purpose
Keep the Monte Carlo inputs consistent across installed simulations, source checkouts and evaluation reports.

## Requirements

### Requirement: Consistent Monte Carlo measurements
The runtime and evaluation MUST read the same measurements. Installed wheels MUST carry the reviewed table without requiring a network download.

#### Scenario: Clean installation
- **WHEN** no custom measurement file is present
- **THEN** the installed runtime uses the versioned table shipped in the wheel

#### Scenario: Selected root
- **WHEN** a configured root contains mc_measured_v1.json
- **THEN** its values take precedence even after another root was used in the same process

#### Scenario: Missing data
- **WHEN** neither a local nor a packaged table is available
- **THEN** the existing numerical defaults remain in effect

#### Scenario: No observed neutralisations
- **WHEN** a circuit has a measured zero rate
- **THEN** the pooled rate still applies
