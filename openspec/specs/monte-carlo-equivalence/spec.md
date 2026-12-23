# monte-carlo-equivalence Specification

## Purpose
Keep strategy scores reproducible when rival intervals are missing.

## Requirements

### Requirement: Stable fallback scoring
The fallback MUST preserve the 500-draw budget, random sequence and strategy scores when usable gaps are absent.

#### Scenario: No usable intervals
- **WHEN** the fallback is selected
- **THEN** preserve the pace draw and scalar reference results

#### Scenario: Live gaps
- **WHEN** rivals have usable intervals
- **THEN** use the existing position projection
