# strategy-first-run Specification

## Purpose
Prepare strategy data consistently for installed and checkout consumers before the first replay.

## Requirements

### Requirement: Shared data preparation
CLI, Arcade and backend SHALL use the same canonical data root and prepare missing resources for a selected race.

#### Scenario: Clean or cached launch
- **WHEN** a supported race is selected, including an undownloaded round in the full CLI calendar
- **THEN** the surface reports preparation, obtains missing resources and reuses them on subsequent runs

#### Scenario: Override
- **WHEN** the data root is overridden
- **THEN** absolute and relative paths resolve consistently across consumers regardless of checkout layout

### Requirement: Historical radio delivery
Replays SHALL consume private transcripts by lap and retain local Whisper for missing or incoming audio.

#### Scenario: Cached audio
- **WHEN** audio exists without transcripts
- **THEN** a private transcript directory can supply cached text without an audio download and future messages remain unavailable to earlier laps

#### Scenario: An overlapping radio
- **WHEN** another driver finishes the source lap after the current decision cutoff
- **THEN** the radio is held until an eligible later decision
- **AND** an on-arrival replay transcribes only a missing clip for the released message

#### Scenario: Timing archive unavailable
- **WHEN** Arcade cannot load the external timing session
- **THEN** it reports the selected race and suggests checking FastF1 access or a trusted cached session

### Requirement: Backend warmup
The backend SHALL expose a bounded POST /api/v1/strategy/warmup for validated races and local model preparation.

#### Scenario: Offline inference profile
- **WHEN** a client requests preparation without an LLM
- **THEN** the response reports actual readiness and no provider is invoked
