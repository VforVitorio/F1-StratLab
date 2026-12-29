# Spec Delta

## Purpose

Keep Compare responsive without changing when users request results or how charts display them. Sol verifies cache and chart contracts independently against the production baseline.

## ADDED Requirements

### Requirement: Comparison intent and session reuse

The webapp SHALL preserve the existing Compare gate and deep links. Any optional preparation SHALL use the existing session key and remain independent of comparison results.

#### Scenario: Explicit pair selection

- **WHEN** a user selects two distinct drivers without clicking Compare
- **THEN** no comparison result is requested and at most one optional session warmup is sent for that selection
- **AND** changing drivers within that session or rerendering does not repeat the warmup

#### Scenario: Immediate click or failed preparation

- **WHEN** Compare is pressed during a warmup or after a failed warmup
- **THEN** the ordinary comparison proceeds without waiting for the warmup response in the browser
- **AND** overlapping successful loads share one FastF1 parse per cold key in a single backend process

#### Scenario: Switching sessions and opening links

- **WHEN** the user changes year, GP or session during preparation or opens an existing runnable comparison link
- **THEN** only the requested selection can supply results and the link needs no extra driver selection

### Requirement: Chart delivery and parity

The production webapp SHALL keep the chart runtime outside the initial Home dependency tree and preserve existing chart behavior across routes.

#### Scenario: First and subsequent chart views

- **WHEN** a user opens a chart route directly or navigates from Home
- **THEN** each supported chart retains its data, theme, interactions, resize behavior and available exports
- **AND** comparison playback, seeking and finish values match the baseline

### Requirement: Evidence for adopting an optimization

Each experiment SHALL have a separate decision based on matched production measurements.

#### Scenario: Marginal or harmful change

- **WHEN** transfer or wait improvements fall within baseline variation or a correctness regression appears
- **THEN** retain the original path for that experiment and record the evidence and decision
