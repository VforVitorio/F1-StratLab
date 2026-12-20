# n14-artifact-activation Specification

## Purpose
Keep the N14 estimator, calibrator, feature manifest and labeled data on a single verified snapshot.

## Requirements

### Requirement: Activate a matched N14 bundle
A fresh installation SHALL resolve the approved race-level prior and its estimator, calibrator and manifest at one immutable revision.

#### Scenario: Download and serve
- **WHEN** a new installation downloads the pinned snapshot
- **THEN** all four artifacts match the verified build and both inference adapters use the season-specific prior

#### Scenario: Preserve previous versions
- **WHEN** the candidate is published
- **THEN** the dataset main branch and all other artifacts remain unchanged
