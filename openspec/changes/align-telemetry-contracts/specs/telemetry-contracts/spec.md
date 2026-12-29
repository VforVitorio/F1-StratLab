## ADDED Requirements

### Requirement: Discrete brake data
The comparison route SHALL return measured brake states for both laps.

#### Scenario: An intermediate distance
- **WHEN** a grid point lies between samples
- **THEN** select the nearest brake state, preferring the earlier sample at ties and preserving continuous channels and the grid

### Requirement: Tool result summaries
Successful tool events SHALL contain a safe local summary without extra provider requests.

#### Scenario: Empty or non-finite evidence
- **WHEN** either summary mode encounters empty results or nested non-finite numbers
- **THEN** retain valid JSON, tool identity, event order and a nonempty safe summary

#### Scenario: Missing report synthesis
- **WHEN** the report action receives blank text or only the local tool summary
- **THEN** keep the report history unchanged and offer a retry

### Requirement: Compatible simulation requests
Simulation SHALL accept the optional driver2 input without altering the strategy result.

#### Scenario: Optional rival supplied
- **WHEN** callers supply or omit driver2
- **THEN** preserve existing outputs and the separately supported head-to-head behavior and document compatibility in the API
