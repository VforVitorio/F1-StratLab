# pace-season-clusters Specification

## Purpose
Keep circuit labels consistent with the annual feature frames used by the Pace model.

## Requirements

### Requirement: Encode circuit labels by race year
Pace SHALL use the Cluster value in the corresponding annual featured dataset for the normalized GP.

#### Scenario: Barcelona changes cluster
- **WHEN** Pace constructs feature rows for Barcelona in 2023, 2024 and 2025
- **THEN** the labels are 3, 3 and 1 respectively

#### Scenario: Missing key
- **WHEN** the supplied season or GP has no label
- **THEN** Pace returns -1 without borrowing another season's label
