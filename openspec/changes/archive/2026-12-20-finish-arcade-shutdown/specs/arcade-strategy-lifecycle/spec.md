## ADDED Requirements

### Requirement: Complete companion shutdown
Arcade SHALL reject late clients and verify forced process exit.

#### Scenario: Late accept
- **WHEN** a stream connection finishes after stop
- **THEN** the socket closes without registering a subscriber

#### Scenario: Unresponsive companion
- **WHEN** graceful termination fails
- **THEN** Arcade attempts a forced stop, waits for exit and retains the process handle if exit is unconfirmed
