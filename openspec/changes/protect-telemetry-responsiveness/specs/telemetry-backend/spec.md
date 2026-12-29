## ADDED Requirements

### Requirement: Responsive handlers
Telemetry SHALL serve independent health requests while slow comparison, chat, compression and provider work is pending.

#### Scenario: Concurrent operations
- **WHEN** a session load or provider request is deliberately delayed
- **THEN** health can finish before release and the original response preserves its contract

#### Scenario: Error or cancellation
- **WHEN** a provider times out or the client disconnects
- **THEN** other requests continue and the stream does not consume unbounded work

### Requirement: Compatible cleanup
Backend cleanup SHALL preserve mounted routes, schemas, authentication and active callers.

#### Scenario: Fresh import
- **WHEN** the server starts after unused definitions are removed
- **THEN** OpenAPI and the supported web and MCP consumers remain compatible
