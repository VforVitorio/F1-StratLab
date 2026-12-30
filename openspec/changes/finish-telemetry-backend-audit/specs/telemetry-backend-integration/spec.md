## ADDED Requirements

### Requirement: Stable telemetry contracts
The backend SHALL expose stable operation identifiers, typed responses and public errors. Lap validity and personal best SHALL be independent.
#### Scenario: An accurate slower lap
- **WHEN** an accurate lap is not a personal best
- **THEN** the API, tool and dashboard retain its validity without labeling it a personal best

### Requirement: Bounded streaming lifecycle
The service SHALL reject invalid inputs before streaming and preserve terminal frames, idle heartbeats and cancellation.
#### Scenario: Slow replay
- **WHEN** a valid replay stalls before a lap
- **THEN** an elapsed-time heartbeat keeps the stream alive and disconnect stops additional work

### Requirement: Shared historical data
REST and MCP SHALL resolve the same session, driver, circuit and lap state and retain prediction semantics.
#### Scenario: Multiple events in a country
- **WHEN** two events use different circuits
- **THEN** each uses its own track length

### Requirement: Production startup
The default backend SHALL start without automatic reload and retain the configured FastF1 cache across recreation.
#### Scenario: Container recreation
- **WHEN** a backend container is recreated with the same cache mount
- **THEN** a previously written cache entry remains readable
