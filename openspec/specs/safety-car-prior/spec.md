# safety-car-prior Specification

## Purpose
Build and evaluate an N14 race-level prior using earlier seasons only.

## Requirements

### Requirement: safety-car-prior
The builder SHALL weight each prior race once and export its feature contract, data, model and calibrator together.

#### Scenario: Late intervention
- **WHEN** a later row has a positive label
- **THEN** its race counts once regardless of lap count or ordering

#### Scenario: No history
- **WHEN** there is no earlier race in this cluster
- **THEN** the prior is 0.15

#### Scenario: Season boundary
- **WHEN** 2025 outcomes change
- **THEN** training rows and fitted estimators remain unchanged
