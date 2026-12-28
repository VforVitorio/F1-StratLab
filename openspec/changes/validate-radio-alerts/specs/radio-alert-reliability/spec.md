## ADDED Requirements

### Requirement: Radio evidence
The system SHALL keep unusable driver speech out of alert routing and synthesis without suppressing genuine short calls or official race-control events.

#### Scenario: Mixed lap
- **WHEN** a lap includes silence, blank text, noise, a repeated transcription artifact, a valid short warning and a race-control event
- **THEN** unusable entries cannot trigger alerts, the valid warning keeps its driver and lap, and the official event follows its own rules

#### Scenario: Repeated valid order
- **WHEN** an intelligible short order repeats words for emphasis
- **THEN** repetition alone does not discard it or turn it into a warning

### Requirement: Private cache and timing
The system SHALL preserve available Whisper quality evidence privately and respect the decision cutoff on cold and warm runs.

#### Scenario: Mixed cache generations
- **WHEN** a text-only entry, a new transcription and a failed recording are read
- **THEN** the legacy quality remains unknown, available segment scores survive a round trip and the failed recording remains retryable

#### Scenario: Future or late speech
- **WHEN** a later recording is cached or its recognition completes after the decision
- **THEN** neither replay nor a rewind may insert that evidence into an earlier decision

#### Scenario: Different decision clocks
- **WHEN** the same lap number denotes an earlier session time on a different surface
- **THEN** the destination waits for the recorded session time and the sender's natural eligibility before exposing the transcript

### Requirement: Independent evaluation
The evaluation SHALL use existing labels only, assess intent and any verified sentiment signal on validation examples separate from training and final assessment and publish only aggregate results. Controlled audio and unlabelled 2025 replay SHALL be reported separately from text metrics.

#### Scenario: Paired evaluation
- **WHEN** the frozen policy and baseline are evaluated on identical historical test inputs
- **THEN** report false alerts, missed calls, precision, recall, F1, coverage and error categories, counting discarded actionable calls as misses

#### Scenario: Inadequate labels
- **WHEN** labels or split provenance are missing for a particular metric
- **THEN** the evaluation reports the gap and does not claim held-out performance or promote unsupported thresholds

### Requirement: Sentiment decoding
The runtime SHALL preserve the class order of the verified historical model and keep sentiment informational.

#### Scenario: Known and replacement weights
- **WHEN** the verified N03 weights are loaded
- **THEN** decode columns as positive, neutral and negative without changing the predicted confidence, and retain configured behavior for other weights and explicit overrides
