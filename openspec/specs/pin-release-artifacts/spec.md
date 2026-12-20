# pin-release-artifacts Specification

## Purpose
Tie a release wheel to the tagged source tree, Telemetry gitlink and first-party data and model snapshot.

## Requirements

### Requirement: pin-release-artifacts
Each new release SHALL identify its source commit, Telemetry gitlink, first-party data and model revision, and wheel digest.

#### Scenario: Different source at same version
- **WHEN** the build checkout or Telemetry checkout differs from the tag
- **THEN** publication fails

#### Scenario: Mismatched artifacts
- **WHEN** a wheel version, Telemetry source or dataset revision differs from the checkout
- **THEN** verification fails

#### Scenario: Cold install
- **WHEN** the cache is empty
- **THEN** the installed package requests the recorded revision for both data and weights
