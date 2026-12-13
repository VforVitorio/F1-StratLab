# Spec Delta

## MODIFIED Requirements

### Requirement: Explicit simulation selection

The alternative simulation SHALL remain available by explicit module invocation. The f1-strat wizard SHALL dispatch valid selections to a persistent worker bound to the selected provider and the worker SHALL use the modular one-run path. The standalone f1-sim command SHALL continue to delegate to the protected PMV, which SHALL remain unchanged and directly usable by existing measurement tools.

#### Scenario: Existing callers

- **WHEN** a single-driver or H2H launch starts through f1-strat with a valid selection
- **THEN** it dispatches the selection to the active provider-bound worker
- **AND** consecutive selections with the same provider reuse that worker
- **AND** the H2H run tracks the selected rival in the same inference stream
- **AND** direct f1-sim use still reaches the protected PMV

#### Scenario: Direct measurement

- **WHEN** the cost probe or window recorder imports the PMV parser and runner
- **THEN** each can parse its existing arguments and observe each processed lap through its existing instrumentation

#### Scenario: Independent invocation

- **WHEN** the alternative module receives valid arguments
- **THEN** it completes a simulation without calling the PMV runner or requiring a menu session

#### Scenario: Quit before selecting a simulation

- **WHEN** a user quits f1-strat before selecting Single Driver or Head-to-Head
- **THEN** the wizard exits without creating a worker process or loading heavy models

### Requirement: Provider selection

Rich synthesis SHALL honor an explicit provider, then the effective environment including dotenv, then the built-in LM Studio default. Offline inference SHALL use no LLM client and SHALL leave the provider setting untouched. Provider clients SHALL remain scoped to their process. The f1-strat worker SHALL use one provider for its lifetime and a provider change SHALL replace the worker before inference.

#### Scenario: Rich profile

- **WHEN** an explicit provider conflicts with the environment
- **THEN** the selected provider and displayed mode reflect the flag
- **AND** removing the flag preserves the configured provider or uses lmstudio if unset

#### Scenario: Offline profile

- **WHEN** --no-llm is set even with a provider flag or a reachable server
- **THEN** the run displays offline mode, constructs no LLM client and makes no model-provider requests

#### Scenario: Provider transition between worker processes

- **WHEN** consecutive f1-strat runs select different providers
- **THEN** the previous worker is fully stopped before a new worker starts
- **AND** the next inference uses only clients initialized for the selected provider
- **AND** no-LLM runs construct or invoke zero LLM clients

#### Scenario: Corrected race data is reloaded

- **WHEN** a selected race is missing, unreadable or has no usable driver laps, and its parquet is later corrected at the same path
- **THEN** the next menu lookup and preflight read the current file instead of reusing a cached failure or empty result
- **AND** switching from race A to race B and back to A uses current participants and lap limits
- **AND** f1-strat and f1-sim share the canonical `scripts.cli.pickers` module cache
- **AND** successful data from an unchanged file can remain cached

## ADDED Requirements

### Requirement: Worker request results include status and diagnostics

Each result SHALL report its request identifier, process status, prewarm outcome, radio-corpus counts, counts for OK, ERROR, DNF and INCOMPLETE laps, worker health, and the fatal error type when present.

#### Scenario: Result includes observed run status

- **WHEN** a worker completes a request
- **THEN** its result reports the request, process, prewarm, corpus, lap and health fields
- **AND** it includes a fatal error type when the run stopped with an exception

### Requirement: Worker results report timing and resource construction

Each result SHALL report T0, T1, T2 and model or client construction counts for each resource before and after T1.

#### Scenario: Timing and resource counts are recorded

- **WHEN** a run reaches its first inference or returns before inference
- **THEN** the result preserves every timing marker already observed
- **AND** it reports resource constructions on both sides of T1

### Requirement: Wizard reports non-clean outcomes honestly

The wizard SHALL report runs with ERROR, DNF or INCOMPLETE rows as not clean, even when the one-run function returns status 0. A fallback process status alone SHALL NOT prove that every lap succeeded.

#### Scenario: Recoverable lap errors are reported

- **WHEN** a simulation renders one or more error rows and its process status is zero
- **THEN** the worker result includes the per-lap error count
- **AND** the wizard reports the run as completed with errors
- **AND** a fallback run reports its one-shot status without claiming clean laps from its process status alone

#### Scenario: Best-effort prewarm fails

- **WHEN** model prewarm raises an exception that the one-run path records as best-effort
- **THEN** the worker result records prewarm failure
- **AND** the run is not counted as a valid warm-performance sample

#### Scenario: Fatal error preserves completed lap results

- **WHEN** a fatal exception ends the run after one or more laps have rendered
- **THEN** the worker result preserves the lap-status counts and T0/T1/T2 already observed
- **AND** it reports the error type, marks the worker unhealthy and retires it

#### Scenario: DNF and incomplete laps are not reported as clean

- **WHEN** a run has DNF or INCOMPLETE rows and no ERROR rows
- **THEN** the run summary reports those outcomes
- **AND** it does not display an all-laps-OK status

### Requirement: Worker dispatch does not replay a simulation

The wizard SHALL use the one-shot fallback at most once and only before the parent begins sending a RUN request. Once sending RUN begins, a missing acknowledgement, worker exit, unhealthy Qdrant state or 30 minutes without a progress message SHALL be reported as a failed run, the worker SHALL be retired, and the simulation SHALL NOT start again.

#### Scenario: Worker is unavailable before dispatch

- **WHEN** the worker cannot start or misses its READY deadline before RUN sending begins
- **THEN** the wizard reports that it used the one-shot fallback
- **AND** it runs the selected simulation at most once
- **AND** it distinguishes a fallback process that exited from a fallback that could not start

#### Scenario: One-shot fallback cannot start

- **WHEN** the fallback process cannot be launched
- **THEN** the wizard reports that no simulation ran
- **AND** it does not describe a process exit or refer to lap output that does not exist

#### Scenario: Worker fails after dispatch starts

- **WHEN** the worker exits or stops responding after the parent begins sending RUN
- **THEN** the wizard reports the selected run as failed
- **AND** it does not replay the run through the worker or one-shot fallback

#### Scenario: Worker never accepts a dispatched request

- **WHEN** RUN may have reached the worker but no matching ACCEPTED response arrives
- **THEN** the parent retires the worker and reports the request as failed
- **AND** it does not replay that request through the worker or one-shot fallback

#### Scenario: Worker remains alive without progress

- **WHEN** a RUN is in progress and the child remains alive but sends no progress for 30 minutes
- **THEN** the parent terminates and retires the worker
- **AND** it reports the request as failed without replaying it

#### Scenario: Pipe frame is incomplete

- **WHEN** the child begins a protocol message and then stops writing before the frame is complete
- **THEN** the parent continues to enforce the same response deadline without blocking in `recv`
- **AND** it retires the worker without replaying the run

#### Scenario: Worker progress continues during a long run

- **WHEN** the worker sends a progress message for setup or a lap boundary
- **THEN** the no-progress deadline restarts from that message
- **AND** the parent continues waiting for the same request without starting another run

### Requirement: Local Qdrant storage is released between runs

If a run opens the local RAG store, the worker SHALL release its Qdrant client before returning control to the menu while retaining reusable embedding resources. A later RAG query SHALL reopen and validate the store before use. A failed initialization, reopen or close SHALL NOT leave a partial client holding the exclusive lock.

#### Scenario: Another process uses the store between runs

- **WHEN** a worker run has queried the local RAG store and returned to the menu
- **THEN** a separate process can open and query the same Qdrant directory while the worker remains alive
- **AND** a later worker request can reopen the store and retrieve the expected passages using the retained embedding model

#### Scenario: Store changes while the worker is idle

- **WHEN** the collection, vector dimensions or index manifest changes while the worker has released its Qdrant client
- **THEN** the next worker query validates the reopened store before returning retrieval results
- **AND** an incompatible store is reported without using stale client state

#### Scenario: Store client cannot be released or reopened

- **WHEN** the worker cannot close or safely reopen its Qdrant client
- **THEN** the worker reports the storage failure and is retired before another menu run
- **AND** it does not report successful lock release or continue with stale client state

#### Scenario: Fatal store failure survives lap error conversion

- **WHEN** an incompatible store initialization or reopen fails during inference and the lap pipeline converts the exception into an ERROR row
- **THEN** the worker result still reports unhealthy storage state
- **AND** the parent retires that worker before another request and does not replay the failed run

#### Scenario: Another process owns the lock during a RAG query

- **WHEN** another process holds the local Qdrant lock when N30 attempts retrieval
- **THEN** the existing N30 lock-degradation behavior applies to that query
- **AND** the worker does not claim that regulation retrieval succeeded
- **AND** the worker remains available to retry retrieval after the external lock is released

#### Scenario: Reopened store fails validation

- **WHEN** a reopened client finds a missing collection or an incompatible vector dimension or manifest
- **THEN** the partial client is closed and the worker reports unhealthy storage state
- **AND** the worker is retired before it accepts another run

### Requirement: Warm worker startup has a measurable budget

On the documented reference machine with local data and model assets available, the median startup latency of five valid warm runs after one cold run SHALL be at most five seconds for each provider selection.

#### Scenario: Measure warm startup and first recommendation separately

- **WHEN** each provider selection completes one cold run followed by five warm runs with the same configuration
- **THEN** startup time is measured from provider confirmation before preflight and dispatch to immediately before the first eligible shared-engine run_lap call, after race state and radio preparation
- **AND** the median of the five valid warm startup measurements is at most five seconds
- **AND** compatible model resources are reused across all five warm requests, with constructions counted per resource
- **AND** time to the first correctly rendered recommendation, cold-start time, provider-transition time, machine, Python version and asset/cache conditions are reported separately

#### Scenario: Degraded runs do not satisfy the warm budget

- **WHEN** a candidate warm sample has a missing or incorrect rendered recommendation, an ERROR, DNF or INCOMPLETE lap, a prewarm failure, a fallback, a changed worker PID, a provider mismatch, an unexpected radio-corpus fallback, or a required model/client/resource reconstruction during the warm request or after T1
- **THEN** the sample is reported as degraded and SHALL NOT count toward the five-run median
- **AND** every discarded attempt and its cause are reported
- **AND** the expected local radio-corpus counts are recorded and a corpus fallback invalidates the sample
- **AND** the cause is resolved or the measured target is reported as unmet
