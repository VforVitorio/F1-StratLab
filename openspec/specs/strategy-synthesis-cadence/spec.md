# strategy-synthesis-cadence Specification

## Purpose
Avoid repeating N31 explanations on quiet Arcade laps without skipping the current strategy calculation.

## Requirements

### Requirement: Optional rich Arcade cadence
Rich Arcade MUST run specialist inference and Monte Carlo every eligible lap and may reuse only a valid previous synthesis within the same replay.

#### Scenario: Quiet lap
- **WHEN** reuse is enabled and no trigger has fired
- **THEN** reuse the previous synthesis with fresh scenario scores and current guard checks

#### Scenario: Trigger
- **WHEN** routing, preferred strategy or tyre warning changes, alerts are nonempty or the interval expires
- **THEN** request fresh synthesis on that lap

#### Scenario: Invalid history
- **WHEN** a replay starts, skips a lap, changes session or has an invalid plan
- **THEN** request a new synthesis and never reuse an invalid decision

#### Scenario: Failure
- **WHEN** a fresh synthesis fails
- **THEN** do not advance the reuse interval or silently present a stale recommendation

#### Scenario: Do not renew a time-sensitive contingency
- **WHEN** a hold is reused on a quiet lap
- **THEN** the dashboard identifies the source lap and does not present previous contingencies as newly issued
- **AND** the next prompt counts only actual synthesis calls for pit targets
