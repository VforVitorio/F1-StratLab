# Spec Delta

## Purpose

Make historical race decisions reproducible at the chosen lap and preserve reliable replay and telemetry delivery.

## ADDED Requirements

### Requirement: Decision cutoff

Earlier tyre and safety-car features SHALL depend only on observations available through the selected lap.

#### Scenario: Later event or faster lap
- **WHEN** later lap times, incident flags or sectors change or are removed
- **THEN** earlier features, scores and seeded recommendations remain equal for equivalent available evidence, including after a seek or restart

#### Scenario: Corrections and historical priors
- **WHEN** a later stint boundary, weather reading, pace reference, pit label or stop becomes available
- **THEN** the observation cannot revise earlier decision inputs, while later requests can use corrections that are already available and the historical viewer retains its retrospective data

#### Scenario: An active incident on a quiet lap
- **WHEN** a prior deployment remains in force and no new message arrives
- **THEN** the current state and available history remain usable regardless of playback or transcription settings, without including later releases

### Requirement: Viewer startup

Arcade SHALL limit the environment inherited by its optional viewer.

#### Scenario: Local strategy credentials are configured
- **WHEN** Arcade starts a viewer on the existing stream
- **THEN** the child receives desktop startup paths and the checkout location without inheriting application secrets or provider settings

### Requirement: Offline replay readiness

Replay preparation SHALL distinguish an existing unchecked file from a verified replay and preserve usable files during failure.

#### Scenario: Legacy file and missing timing
- **WHEN** a legacy file has no evidence to verify its tyre windows
- **THEN** offline playback remains possible and the operator can explicitly attempt a refresh without losing the previous file

### Requirement: Telemetry isolation

The backend SHALL preserve field order, missing values and full-field gap semantics for filtered requests while isolating unrelated callers.

#### Scenario: Incomplete race
- **WHEN** raw laps are empty or timing is sparse
- **THEN** the service returns usable data with consistent fallback or explicit unavailable gaps and can recover after a healthy reload

#### Scenario: Concurrent access
- **WHEN** clients race to load, refresh or cancel requests for a season
- **THEN** readers cannot publish stale results after invalidation or mutate shared data and unrelated seasons can progress independently

### Requirement: Observable behavior

Tests SHALL verify actual chart and domain outcomes on supported runtimes.

#### Scenario: Same-lap status change
- **WHEN** a prediction becomes inactive and then active
- **THEN** the chart and its accessible description agree and a deliberately stale label fails verification

#### Scenario: No usable fastest lap
- **WHEN** a session contains no qualifying fastest lap
- **THEN** the domain error remains observable across supported FastF1 versions

### Requirement: Performance with parity

Optimizations SHALL preserve replay channels and route contracts and require measured evidence.

#### Scenario: A known or unknown roster
- **WHEN** a driver list is requested
- **THEN** an exact verified session can use its roster and any missing entry retains the normal loading path

#### Scenario: A measured trade-off
- **WHEN** a proposed change fails parity or cannot demonstrate a repeatable improvement
- **THEN** keep the working implementation and record the measurement and limitations
