# pitwall-tyres Specification

## Purpose
Display the observed starting compound without assuming an age or revealing a future lap.

## Requirements

### Requirement: First-lap compound
Arcade SHALL retain numeric compound and publish compound_name as a known tyre name or null for each driver. PITWALL SHALL respect per-driver lap completion.

#### Scenario: Before a completed lap
- **WHEN** a driver has no completed row and the tick identifies a tyre
- **THEN** the tower displays its initial without an age

#### Scenario: Unknown compound
- **WHEN** no row exists and the name is missing or unknown
- **THEN** the tower displays a dash even when the numeric code is medium

#### Scenario: Completed lap and rewind
- **WHEN** a completed lap is available
- **THEN** its repaired compound and known age take precedence
- **AND** rewinding before that lap removes its age and restores the tick-based display
