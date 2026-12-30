# Spec Delta

## Purpose

Protect the Telemetry React app against visible regressions in the reconstructed 37-state catalog.

## ADDED Requirements

### Requirement: Catalog coverage

The suite SHALL check a fixed manifest of 37 distinct named React states and preserve the distinction between reconstructed names and historical evidence.

#### Scenario: Complete run
- **WHEN** the coordinator runs the catalog
- **THEN** each of 5 chat, 3 comparison, 3 dashboard, 8 lab, 10 race, 7 strategy and 1 theme states has a matching visible state assertion and one React screenshot

#### Scenario: Incomplete coverage
- **WHEN** a recipe is skipped, duplicated, absent or reaches the wrong view
- **THEN** verification fails and identifies the affected state

### Requirement: Reproducible captures

The suite SHALL use the same pinned browser environment, viewport, local data, clock and motion controls locally and in CI.

#### Scenario: Repeat an unchanged build
- **WHEN** two fresh runs compare the same build with reviewed React baselines
- **THEN** both runs pass all 37 comparisons without writing baselines or contacting external services

#### Scenario: Unexpected request
- **WHEN** the application requests an unregistered API response or external resource
- **THEN** the harness blocks it and fails the affected test

### Requirement: Reviewed baseline lifecycle

The Telemetry webapp workflow SHALL compare against versioned React baselines after stability and sensitivity checks pass. Only explicit local updates may regenerate candidates for review.

#### Scenario: Deliberate regression
- **WHEN** a test-only style change visibly displaces a decision banner
- **THEN** comparison fails for that state with expected, actual and diff images and passes after removing the change

#### Scenario: Missing baseline
- **WHEN** a required image is missing during verification
- **THEN** the check fails without creating or accepting a replacement

#### Scenario: Historical reference
- **WHEN** reviewers compare the six available Streamlit landing images with current screens
- **THEN** they record coverage gaps separately and use only reviewed SPA captures for pixel comparison
