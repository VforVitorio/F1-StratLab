# pitwall-keyboard-readouts Specification

## Purpose
Let keyboard users inspect PITWALL charts without interrupting the live feed.

## Requirements

### Requirement: Inspect plots without a pointer
Each populated plot SHALL expose visible keyboard focus, a name and a text alternative for its selection. Focus alone SHALL NOT open a readout.

#### Scenario: Inspect a distance
- **WHEN** a user presses Left or Right in TRACES
- **THEN** the cursor moves in one-metre steps, or 100 metres with Shift, within the available range and shows the same values as pointer inspection

#### Scenario: Inspect a lap
- **WHEN** a user presses Left or Right in race trace, pace or tyre predictions
- **THEN** the selection moves by one lap within the domain, preserving gaps and predicted values

### Requirement: Inspect the pace grid
Race pace SHALL support two-dimensional navigation within its visible data.

#### Scenario: Select a cell
- **WHEN** the user navigates with arrows
- **THEN** the selected cell stays in view and identifies its lap and driver, including missing values

### Requirement: Manage the inspection lifecycle
The five surfaces SHALL support Home and End, Escape, Tab and pointer interaction without a focus trap.

#### Scenario: Preserve or clear a selection
- **WHEN** live data advances
- **THEN** a valid keyboard coordinate stays fixed, invalid selections clear and no live region repeats every tick

#### Scenario: End inspection
- **WHEN** the user presses Escape or leaves the focused surface
- **THEN** the keyboard selection clears and normal pointer and live behaviour remain available
