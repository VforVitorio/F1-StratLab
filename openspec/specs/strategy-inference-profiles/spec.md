# strategy-inference-profiles Specification

## Purpose
Choose rich, fast or offline inference while keeping each race independent.

## Requirements

### Requirement: Per-lap inference profiles
The simulation engine SHALL offer rich, fast and no-llm independently of provider selection.

#### Scenario: Normal execution
- **WHEN** a provider is enabled without an explicit profile or Arcade cadence opt-in
- **THEN** rich synthesizes a final recommendation on each eligible lap

#### Scenario: Fast execution
- **WHEN** fast operates on consecutive laps
- **THEN** N31 runs only on initial, discontinuous, event or configured interval triggers and quiet laps use current scores and safeguards

#### Scenario: Offline priority
- **WHEN** no-llm is requested
- **THEN** no provider is built or called including during warmup

#### Scenario: Session isolation
- **WHEN** a new race starts
- **THEN** previous cadence and decisions cannot affect the first lap

#### Scenario: Event policy
- **WHEN** the active specialists, best Monte Carlo action, tyre warning or neutralisation status changes, or a new alert arrives
- **THEN** fast requests fresh synthesis and resets the quiet interval
- **AND** an unchanged Safety Car reassertion alone does not count as a new alert

#### Scenario: Stop without a specialist plan
- **WHEN** a stop wins Monte Carlo without an active pit specialist
- **THEN** fast requests a fresh synthesis for the missing stop plan

#### Scenario: Repeated radio text
- **WHEN** two clips have identical text but different source laps or timestamps
- **THEN** fast treats the second alert as new while ignoring a replay of the same clip

#### Scenario: Coherent pit plan
- **WHEN** the final action differs from the pit specialist suggestion
- **THEN** a stay-out recommendation cannot inherit a current-lap stop and only an undercut or overcut can name a rival

#### Scenario: Arcade opt-in
- **WHEN** rich Arcade enables synthesis reuse
- **THEN** only the final synthesis is gated and the default rich behavior on other surfaces is unchanged
