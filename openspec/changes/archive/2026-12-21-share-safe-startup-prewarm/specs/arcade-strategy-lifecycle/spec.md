# Spec Delta

## MODIFIED Requirements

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
