# arcade-strategy-lifecycle Specification

## Purpose
Keep Arcade strategy synchronized with playback, including radio history, cancellation and safe shutdown.

## Requirements

### Requirement: Preserve playback and activation
The connector SHALL respect the selected lap range, the displayed lap and the existing profile policy.

#### Scenario: Wait and cancel
- **WHEN** playback pauses before a target lap and the connector is stopped
- **THEN** it exits the wait without publishing a future decision

#### Scenario: Skip and resume
- **WHEN** a lap precedes the requested range, is stale, incomplete or dormant
- **THEN** its radio and race-control context is ingested once without a strategy decision unless manual activation releases a held dormant lap

#### Scenario: Run strategy
- **WHEN** a valid lap is eligible
- **THEN** the deterministic profile follows the existing admissibility and neutralisation rules and the rich profile remains ungated

### Requirement: Preserve setup and publication
Arcade SHALL retain a single strategy thread and the existing shared state and decision schema.

#### Scenario: Initialise
- **WHEN** race data exists
- **THEN** Arcade publishes the start event before shared startup preparation begins
- **AND** reading and augmenting the season overlaps with local model preparation when a worker is available
- **AND** pending transcription finishes before strategy decisions begin
- **AND** the UI event loop remains responsive while preparation runs

#### Scenario: Publish and recover
- **WHEN** an inference fails and a later lap succeeds
- **THEN** the failure is visible until recovery, only successful decisions enter history and normal completion sets finished

#### Scenario: Exit by keyboard
- **WHEN** the viewer presses Escape
- **THEN** Arcade requests strategy cancellation, stops the stream and terminates the companion before closing the window

#### Scenario: Concurrent cancellation
- **WHEN** stopping coincides with a playback advance, a manual wake or an in-flight result
- **THEN** cancellation takes precedence and no later decision is published or marked as a completed replay

#### Scenario: Cancel during startup preparation
- **WHEN** the viewer stops Arcade while model preparation or season loading is running
- **THEN** those active stages finish and the local worker is joined
- **AND** no further audio clip starts once cancellation is observed
- **AND** no later decision is published

#### Scenario: Windows launcher shutdown
- **WHEN** the Windows launcher starts without an explicit audio preference
- **THEN** it selects OpenAL or DirectSound before falling back to silent audio to avoid the observed XAudio2 shutdown error

### Requirement: Complete companion shutdown
Arcade SHALL reject late clients and verify forced process exit.

#### Scenario: Late accept
- **WHEN** a stream connection finishes after stop
- **THEN** the socket closes without registering a subscriber

#### Scenario: Unresponsive companion
- **WHEN** graceful termination fails
- **THEN** Arcade attempts a forced stop, waits for exit and retains the process handle if exit is unconfirmed
