# tire-inference Specification

## Purpose
Use the calibrated tyre models efficiently while preserving their sample budget, uncertainty estimates and warning levels.

## Requirements

### Requirement: Calibrated tyre inference
The tyre agent MUST preserve the calibrated distribution and warning bands at the configured sample count.

#### Scenario: Shared inputs
- **WHEN** two tools use identical inputs in one lap
- **THEN** reuse the same feature computation without sharing it with another lap or driver

#### Scenario: Dropout sampling
- **WHEN** a dry compound has a trained model
- **THEN** use all configured draws and restore the sampling mode even on failure
- **AND** replay agents using `preserve_rng=True` must leave the CPU generator unchanged

#### Scenario: Different histories
- **WHEN** a fresh-tyre reference uses a different stint prefix
- **THEN** compute its features separately
