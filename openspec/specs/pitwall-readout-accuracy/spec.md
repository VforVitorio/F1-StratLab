# pitwall-readout-accuracy Specification

## Purpose
Keep PITWALL readouts accurate during missing or delayed updates.

## Requirements

### Requirement: pitwall-readout-accuracy
PITWALL SHALL distinguish missing measurements from zero and keep all relevant lap data visible.

#### Scenario: Missing confidence
- **WHEN** a call lacks confidence or a valid previous lap
- **THEN** no confidence number or previous call is invented

#### Scenario: Degraded pace
- **WHEN** a prediction remains but the current Pace response is absent
- **THEN** the chart identifies it as historical even on the same lap

#### Scenario: Shared axis
- **WHEN** Pace has valid earlier points than the tyre chart
- **THEN** both charts cover the earliest point and retain a common current lap marker
