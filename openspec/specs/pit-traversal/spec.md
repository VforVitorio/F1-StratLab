# pit-traversal Specification

## Purpose
Use the same circuit-specific pit-lane traversal in the installed application and source checkout.

## Requirements

### Requirement: Circuit traversal follows the configured data root
Projection MUST use the selected N15 configuration in source and installed runs, including offline runs without language models.

#### Scenario: Configured circuit
- **WHEN** a checkout and a wheel use the same configured race data
- **THEN** both pass the same circuit traversal to the projection

#### Scenario: Unknown circuit or missing table
- **WHEN** the table or the circuit is absent
- **THEN** the lookup returns no value and the caller retains its fallback

#### Scenario: Different data roots
- **WHEN** a later lookup uses another data root
- **THEN** it cannot reuse a traversal from the previous root
