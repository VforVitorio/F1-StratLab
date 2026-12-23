# strategy-agent-execution Specification

## Purpose
Compute specialist evidence directly and bound the model calls used to explain it.

## Requirements

### Requirement: Direct specialist execution
Specialists SHALL compute required facts without model-selected tool loops.

#### Scenario: Rich reasoning
- **WHEN** rich activates a specialist
- **THEN** at most one structured reasoning call is made per specialist independently of N31

#### Scenario: Fast reasoning
- **WHEN** fast runs a lap
- **THEN** specialist tools produce data with zero specialist model turns

#### Scenario: Conditional agents
- **WHEN** routing requests pit or regulations
- **THEN** only active specialists execute and regulation evidence respects the current season
