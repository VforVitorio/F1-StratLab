# Spec Delta

## Purpose

Allow maintainers to run one strategy simulation independently and compare its decisions and terminal output with the protected PMV while existing commands keep their current behavior.

## ADDED Requirements

### Requirement: Explicit simulation selection

The alternative simulation SHALL run by explicit module invocation. Both public commands SHALL retain their current destinations until a separate decision after parity. The protected runner SHALL remain unchanged and directly usable by existing measurement tools.

#### Scenario: Existing callers

- **WHEN** a single-driver or H2H launch starts through `f1-strat`
- **THEN** it starts one `f1-sim` wrapper process which delegates valid inputs to the PMV
- **AND** direct `f1-sim` use still reaches the PMV

#### Scenario: Direct measurement

- **WHEN** the cost probe or window recorder imports the PMV parser and runner
- **THEN** each can parse its existing arguments and observe each processed lap through its existing instrumentation

#### Scenario: Independent invocation

- **WHEN** the alternative module receives valid arguments
- **THEN** it completes a simulation without calling the PMV runner or requiring a menu session

### Requirement: Validated race selection

Both command paths SHALL enforce the existing strategy CLI season contract and reject invalid selections before importing the simulation runner or heavy strategy modules. The simulation SHALL use the same validated paths, canonical driver, team, optional rival and inclusive lap selection.

#### Scenario: Early exits

- **WHEN** help or version is requested
- **THEN** the command exits successfully before simulation imports
- **WHEN** the requested season is unsupported, the selected files cannot establish 2025, or the race, driver, team, rival or lap selection is invalid
- **THEN** it reports the argument error and exits 2 before simulation imports, including in offline mode

#### Scenario: One driver with an optional rival

- **WHEN** a valid 2025 run selects NOR, McLaren and laps 5 through 7 with custom input paths
- **THEN** the simulation uses those files and processes the selected driver within that range
- **AND** selecting VER as rival adds tracking to the same run without a second inference stream
- **AND** omitting the rival removes the rival column

### Requirement: Provider selection

Rich synthesis SHALL honor an explicit provider, then the effective environment including dotenv, then the built-in LM Studio default. Offline inference SHALL use no LLM client and SHALL leave the provider setting untouched. Provider clients are process-scoped and are not reset between runs. A warm multi-run session SHALL keep one provider per process or rebuild cached clients before switching providers; that behavior belongs to #237.

#### Scenario: Rich profile

- **WHEN** an explicit provider conflicts with the environment
- **THEN** the selected provider and displayed mode reflect the flag
- **AND** removing the flag preserves the configured provider or uses `lmstudio` if unset

#### Scenario: Offline profile

- **WHEN** `--no-llm` is set even with a provider flag or a reachable server
- **THEN** the run displays offline mode, constructs no LLM client and makes no model-provider requests

### Requirement: Per-run race state

The simulation SHALL preserve decision history and safety-car tracking across eligible laps within one run. Each invocation SHALL start with fresh race state, decision memory, counters and display state.

#### Scenario: Consecutive runs in one process

- **WHEN** the first run records a recommendation and an active safety car and the second starts
- **THEN** the second run sees neither previous recommendation nor safety-car override
- **AND** its first display and summary contain only its own results

#### Scenario: Radio and race control

- **WHEN** a corpus is available
- **THEN** its radio and race control messages take precedence over synthetic events and safety-car state persists according to the existing tracker
- **WHEN** the corpus is disabled or fails to load
- **THEN** synthetic events follow the configured cadence and a load failure retains the warning

### Requirement: Lap outcomes

Each eligible lap SHALL use one shared inference in the selected profile. History, detail and counters SHALL derive from that result. Skipped laps SHALL preserve PMV status handling. A recoverable inference error SHALL remain visible even when the process exits successfully.

#### Scenario: Eligible lap

- **WHEN** inference completes
- **THEN** the recommendation is recorded once and the panel uses the returned agent outputs
- **AND** a displayed explanation of a changed call uses the history available before the recommendation

#### Scenario: Excluded or incomplete lap

- **WHEN** a lap lies outside the selected range
- **THEN** it produces neither inference nor a history row
- **WHEN** an in-range lap lacks the driver or required position, tyre life or lap time
- **THEN** the run emits the corresponding DNF or INCOMPLETE row without inference or a memory record

#### Scenario: Inference failure

- **WHEN** the engine raises a recoverable exception on a lap
- **THEN** the run reports ERROR, counts the failure, continues to the next lap and lists the error after the summary
- **AND** the error alone does not change the PMV exit status

### Requirement: Terminal history

The simulation SHALL print the history header once and append rows to scrollback. Only the bounded current detail and optional progress indicator SHALL occupy the live region. The final digest SHALL follow the live region.

#### Scenario: Long run in a short terminal

- **WHEN** the number of rows exceeds terminal height
- **THEN** earlier rows remain in scrollback without repainting the history from the top
- **AND** the final summary preserves status, positions, action counts, conditional agent use, radio source, stint and timing

#### Scenario: Interrupted simulation

- **WHEN** the operator interrupts the running simulation
- **THEN** the display closes cleanly, prints one interruption notice and exits 130 without a traceback

### Requirement: Observable parity

On identical local inputs the alternative SHALL match the PMV within each profile for decisions, ordered history, counters, summary and exit status. Only volatile execution timings and terminal transport effects may vary. Verification SHALL make no live provider calls.

#### Scenario: Fixed Melbourne comparison

- **WHEN** both paths run Melbourne 2025, NOR, McLaren, laps 5 through 7 with local assets, first offline and then with deterministic rich responses
- **THEN** each pair produces three successful laps in order, matching results and a complete summary with exit 0
- **AND** the same comparison holds with VER tracked as rival
- **AND** a changed racing time, missing row, error row or different decision fails comparison even with exit 0
