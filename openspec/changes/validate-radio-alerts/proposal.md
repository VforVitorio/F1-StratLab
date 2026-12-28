# Radio alert reliability

## Why

F1-StratLab #306 asks whether a driver recording is usable evidence for a strategy alert. A missing transcript can still reach the classifiers. Existing intent metrics mix training and test texts and do not measure recognition failures.

## What Changes

- Preserve local recognition evidence and distinguish retryable failures from unusable recordings.
- Apply one quality and confidence policy to radio alerts without suppressing official race-control messages or valid short calls.
- Compare the current policy and candidate on existing historical labels and controlled fixtures. Check unlabelled 2025 replay stability separately. Publish only aggregate results.

## Capabilities

### New Capabilities

- `radio-alert-reliability` covers alert eligibility, private evidence and evaluation.

### Modified Capabilities

None.

## Impact

Whisper and transcript caches, N29 and downstream routing, CLI, Arcade, PITWALL, Telemetry consumers and offline evaluation. No new provider, retraining, NER redesign, simulation budget change or release. Separate work on data provenance, transcription and alert routing. The coordinator owns integration and decides whether evidence supports enabling the policy.
