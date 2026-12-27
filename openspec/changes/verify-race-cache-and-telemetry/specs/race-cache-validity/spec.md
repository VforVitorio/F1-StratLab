# Spec Delta

## Purpose

Protect the accuracy of race playback when preparing historical telemetry for Arcade.

## ADDED Requirements

### Requirement: Session identity

A cached replay SHALL represent the requested season, race and compatible data version.

#### Scenario: Cache mismatch
- **WHEN** a cached session identifies a different race or incompatible version
- **THEN** the loader refuses that entry and prepares the requested session or reports the original preparation error

#### Scenario: Valid cache hit
- **WHEN** a matching session is loaded again with unchanged inputs
- **THEN** its replay and compound windows agree with a fresh build
