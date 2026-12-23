## MODIFIED Requirements

### Requirement: Explicit simulation selection

The alternative simulation SHALL remain available by explicit module invocation. The f1-strat wizard SHALL dispatch valid selections to a persistent worker bound to the selected provider and the worker SHALL use the modular one-run path. The standalone f1-sim command SHALL by default delegate to the protected PMV, which SHALL remain unchanged and directly usable by existing measurement tools.

#### Scenario: Existing callers

- **WHEN** a single-driver or H2H launch starts through f1-strat with a valid selection
- **THEN** it dispatches the selection to the active provider-bound worker
- **AND** consecutive selections with the same provider reuse that worker
- **AND** the H2H run tracks the selected rival in the same inference stream
- **AND** default f1-sim use still reaches the protected PMV

#### Scenario: Direct measurement

- **WHEN** the cost probe or window recorder imports the PMV parser and runner
- **THEN** each can parse its existing arguments and observe each processed lap through its existing instrumentation

#### Scenario: Independent invocation

- **WHEN** the alternative module receives valid arguments
- **THEN** it completes a simulation without calling the PMV runner or requiring a menu session

#### Scenario: Quit before selecting a simulation

- **WHEN** a user quits f1-strat before selecting Single Driver or Head-to-Head
- **THEN** the wizard exits without creating a worker process or loading heavy models

#### Scenario: Explicit online options
- **WHEN** an online f1-sim invocation selects fast or opt-in compute warmup
- **THEN** the validated selection runs through the modular CLI with the same provider and race inputs
