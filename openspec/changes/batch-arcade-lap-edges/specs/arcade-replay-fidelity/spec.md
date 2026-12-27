# Spec Delta

## Purpose

Protect the accuracy of race playback when preparing historical telemetry for Arcade.

## ADDED Requirements

### Requirement: Faithful replay

Every driver SHALL retain the reference sample order, values, lap labels and timing for the same race inputs.

#### Scenario: Shared endpoints
- **WHEN** two laps meet at the same timestamp
- **THEN** both laps retain their original boundary behavior and the same frame sequence

#### Scenario: Irregular laps
- **WHEN** laps overlap or a driver stops early
- **THEN** no neighboring interpolated sample leaks into a lap and the driver retains the reference end state
