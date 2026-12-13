# Design

## Context

See proposal.md for the motivation and capability boundaries.

The current f1-strat loop lives in scripts/f1_cli.py. Its Single Driver and Head-to-Head handlers in scripts/cli/runner.py launch scripts/f1_sim.py once per selection. Issue #235 added scripts/cli/simulate.run_simulation and run_cli as a modular one-run path; the standalone f1-sim entry point still dispatches to the protected PMV.

The completed #235 change was archived on this branch and its strategy-cli-execution delta was synced into the main spec. This change modifies that capability and strategy-cli-season-support rather than creating a parallel CLI capability.

The parent process can build and validate the user's selection with scripts.f1_sim.parse_and_validate before it starts a worker. The parsed Namespace contains only small, picklable values. The simulation worker can pass it to the existing one-run composition. Rich output should continue to use the inherited console streams.

Agent weights and provider clients are process-scoped. The local RAG retriever is also cached per process, but its QdrantClient holds an exclusive lock on its storage directory. A local probe confirmed that a second client cannot open the directory until the first client is closed. RagRetriever also owns the embedding model, which should remain loaded while only the Qdrant client is released.

The strategy-cli-season-support spec applies to f1-strat and the one-shot fallback. The interactive worker must continue to preflight 2025 input before model initialization, while direct f1-sim keeps its current 2025 validation behavior.

## Goals / Non-Goals

**Goals:**

- Reuse heavy process resources across sequential runs with the same provider.
- Preserve the provider picker on every run and isolate provider clients by worker process.
- Make each request independent for race data, replay, radio and race-control state, decision memory, summary and rendering.
- Release the local Qdrant lock between runs while retaining the embedding model.
- Preserve terminal output, fallback behavior, 2025 validation, and the protected one-shot PMV.
- Collect a current cold baseline and reproducible warm-run measurements.

**Non-Goals:**

- Change strategy decisions, prompts, model providers or inference algorithms.
- Change f1-sim's public console-script mapping or scripts/run_simulation_cli.py.
- Keep multiple provider workers alive at once.
- Keep a worker or cached model service alive after the user exits f1-strat.
- Retry a simulation after the worker has accepted its request.
- Add a dependency or move packaged entry points.

## Decisions

### One lazily started worker for the selected provider

The parent wizard owns at most one worker. It starts only after the parent has collected a valid selection and completed parse_and_validate. Consecutive runs with the same provider reuse that process. A change among no-LLM, OpenAI and LM Studio closes the old worker before starting another.

This keeps the visible provider choice unchanged and prevents a model client created for one provider from serving another. Keeping one process per provider in parallel would retain more weights and Qdrant resources than the issue needs. Clearing provider clients inside the agent singletons would spread lifecycle changes across agent internals and risk mismatched clients.

### Use multiprocessing spawn and a private Pipe

Create the worker with multiprocessing.get_context("spawn") and a duplex Pipe. A module-level child target receives only the connection and selected provider. The protocol is READY, RUN, ACCEPTED, PROGRESS, RESULT, FAILED and STOP, with a request identifier on each request and response. The parent applies a 30-second READY deadline. After RUN begins, progress at setup stages and lap boundaries resets a 30-minute no-progress deadline. This exceeds two sequential 120-second model requests with the configured five retries and leaves margin, while still bounding a live but stuck child. On expiry, retire the worker and report the run failed. If spawn fails or READY does not arrive, the parent may use the existing one-shot fallback once, but only before it begins sending RUN. The instant sending RUN begins is the no-replay boundary, even if ACCEPTED was not received.

The child inherits terminal handles and renders through Rich on the same console. The Pipe carries only small request and result data. DataFrames, model objects and Rich objects stay in the child. The parent checks the connection and process sentinel with bounded waits. A dedicated reader thread prevents a partial frame from blocking the parent beyond the deadline. Close the unused Pipe endpoint in each process after start.

The child entry point must be import-safe under Windows spawn. f1_cli.py retains its existing __main__ guard. The child accepts requests sequentially and runs the existing modular simulation composition. It calls run_simulation rather than run_cli so KeyboardInterrupt unwinds the Rich and setup contexts without printing a second interruption notice. The worker does not import the PMV runner.

### Preflight once in the parent and preserve the one-shot fallback

The parent converts the selected menu values to the existing f1-sim argument vector and calls parse_and_validate before starting a worker or loading models. Invalid input returns to the menu with the existing validation message. The validated Namespace is sent to the child, where run_simulation creates fresh per-run objects.

The parent records the request start before preflight and dispatch. Beginning to send RUN is the one-way retry boundary: after it begins, a worker crash or no-progress timeout is a failed run and is never replayed. Before that boundary, a failed start or READY timeout may invoke the existing one-shot command once and must report that fallback. Use finite READY and request-progress deadlines even when the child stays alive but never sends a message. The PMV fallback reports its own per-lap summary, but its process status alone is not evidence that every lap succeeded.

The worker returns a small RunResult containing process status, prewarm success, lap-status counts, radio-corpus counts, worker health, a fatal error type and T0/T1/T2 timing markers. If an exception escapes after completed laps, preserve the counts and timestamps collected so far, mark the worker unhealthy and retire it. prewarm_agents exposes whether warming succeeded without changing its best-effort run behavior. The no-LLM profile must construct and invoke zero LLM clients. Record its engine-private resource construction counts instead of inferring reuse from the worker PID. Keep run_simulation's rendering and metrics in the worker. The summary reports ERROR, DNF and INCOMPLETE outcomes instead of marking them as all-OK. The menu uses lap-status counts for H2H completion and never equates status 0 alone with a clean run. The PMV fallback's lap counts remain unknown to the parent, so its status must not be presented as a clean-lap guarantee. A performance sample is valid only when prewarm succeeded, every requested lap produced the expected result, the error count is zero, the provider and PID match, the intended local radio corpus is present, and no required resource was reconstructed during a warm run or after T1.

### Release only the cached Qdrant client at each run boundary

Keep the process-cached RagRetriever and its SentenceTransformer encoder. After every accepted run, use a finally path to close the retriever's QdrantClient before the worker reports completion. A later RAG query lazily opens a new client and validates that the collection, vector dimension and index manifest still match. Any initialization or validation failure other than the recognized external-lock collision closes a partial client when available, marks the worker unhealthy and propagates the error.

If no RAG query created a retriever, cleanup must not create one. The cached retriever reference must remain available so it can reopen its client while retaining the same encoder. A fatal initialization or validation failure closes the partial client when possible, marks the worker unhealthy and retires it after reporting the current run. This is fatal for that worker lifetime; repairing the store does not make that process retryable. The fatal status must reach RunResult even if `laps.py` converted the inference exception into an ERROR row. If the client fails to close, mark the worker unhealthy and retire it before accepting another run. A recognized external Qdrant lock collision is different: preserve the existing N30 degradation for that query, leave the retriever retryable and keep the worker available for a later query. Neither condition may be reported as a successful retrieval or lock release.

Track the cached retriever instance without clearing its LRU entry, so the encoder remains loaded. If another process holds the local lock at the start of a later RAG query, preserve the current N30 lock-degradation behavior for that query and retry opening only on a future query. The known lock signature is classified through the existing `src.rag.store_lock.is_store_locked` helper rather than a second message parser.

On reopen, validate the collection, vector dimension and manifest again because the on-disk index may have changed while the worker was idle. If reopen validation fails for any reason other than the recognized external-lock collision, close the partial client and make the worker unhealthy for the rest of its lifetime. A new worker may retry after the store is repaired.

### Keep run state inside the one-run composition

Each request calls the existing one-run composition, which constructs fresh RaceData, RaceReplayEngine, RadioSession, RunSummary and LapRenderer objects. iter_lap_outcomes creates fresh decision memory. Agent singleton weights remain process-scoped, but each run must pass current race-specific lap data and session metadata before its first inference. Tests verify the values consumed by agents, not only that wrapper objects differ. Do not refactor agent internals; make an additional agent-side reset only if a real cross-run leak is reproduced and the smallest additive change is necessary.

The menu's driver-data lookup caches results by race and path, including failed reads. Keep one canonical `scripts.cli.pickers` module for both f1-strat and f1-sim so preflight and menu lookups share cache state. Key successful entries by path, Grand Prix and file fingerprint; do not cache missing, unreadable or empty results. This permits a corrected file or later valid selection to load current participants without dropping successful, unchanged cache entries. Document the independent Qdrant client and encoder lifetimes in the RAG guide.

### Handle interruption and failure once

The parent owns the single user-facing interrupt notice and exit status 130. The child must allow run_simulation context managers to unwind and return an interruption result without printing a duplicate notice. On normal exit, provider change or worker failure, send STOP when possible and wait for a bounded shutdown period. Use terminate only after cooperative shutdown fails.

If the worker accepts a run and then crashes, exceeds the no-progress deadline or reports unhealthy Qdrant state, report that run as failed and retire the worker. Do not retry it through the fallback. On parent cancellation during startup, stop the child and do not invoke fallback; on cancellation after RUN begins, stop the child and do not replay.

### Measure observable work, not only process setup

Record T0 at provider confirmation in the parent, before preflight and dispatch. Record T1 in `scripts/cli/laps.py` immediately before the first eligible call to shared-engine `run_lap`, after state preparation and radio application. Snapshot resource identities at T1 and again after the run. Report constructions before and after T1 separately. Record T2 after `LapRenderer.render` returns the first valid recommendation row. Distinguish `OK`, `ERROR`, `DNF` and `INCOMPLETE` rows so failed display conversion cannot count as a recommendation. Use perf_counter_ns, whose Windows clock is shared across these processes, and return T1/T2 in RunResult. Run one cold request followed by five consecutive valid warm requests for each provider selection, using deterministic transport doubles for rich modes and local no-LLM inference for the real model path. Keep cold starts, provider transitions and one-shot fallback separate.

Use the benchmark report to record individual T0-T1 and T0-T2 samples, median, worst case, worker PID, per-resource construction counts before/after T1, RSS, available VRAM, Python version, machine and cache/data conditions. A sample is invalid if any requested lap lacks a correct rendered recommendation, has an `ERROR`, `DNF` or `INCOMPLETE` row, prewarm failure, fallback, provider mismatch, changed PID, unexpected radio-corpus degradation or a required model/client/resource reconstructed during the warm request. Report every discarded attempt and cause. Do not use a zero exit code alone as evidence of a valid run. Do not add a public timing flag or a new measurement dependency.

Rich provider tests keep provider resolution, agent factories, ChatOpenAI construction and model routing real. Install a deterministic HTTPX transport in every test child, including the one-shot fallback interpreter, and block DNS and all socket traffic including loopback. An intercepted request must prove the selected provider was actually invoked; any blocked-network attempt invalidates the test even if application code catches it. Test OpenAI-to-LM Studio and the reverse, repeated same-provider reuse, and Rich-to-no-LLM zero client constructions/invocations. Use dummy credentials and endpoint configuration. Existing role-level doubles remain useful for deterministic display parity, not as the only evidence for provider selection. Record the effective provider, configured endpoint/model, worker PID, per-resource construction count and request count without recording credentials or prompts.

The worker result carries the request ID, process status, prewarm result, completed-lap and error counts, and timing markers. A prewarm exception remains best-effort for the run, but it is visible in the result and invalidates a warm-performance sample. A returned process status of zero does not override nonzero run-error counts in the wizard summary.

## Risks / Trade-offs

- **A worker may leak mutable race context through agent singletons.** Verify cross-race reads at the agent boundary. Add a narrow reset only where observed state survives the next request.
- **Qdrant close or reopen can fail.** Keep cleanup in finally, test against a real local Qdrant directory, and retire a worker that cannot release the lock.
- **Rich may render differently in a spawned child on Windows.** Preserve inherited stdout/stderr and inspect real terminal output from f1-strat.
- **Ctrl+C may reach parent and child together.** Keep the parent as the sole printer and test process cleanup, Rich restoration and status 130 on Windows.
- **A worker can die after inference begins.** Report failure without automatic replay to avoid duplicate calls or duplicate output.
- **A failed data lookup can remain cached in the parent.** Verify that a later corrected selection retries the lookup instead of inheriting the failed result.
- **The five-second target is not yet demonstrated on the current code.** Record the real cold baseline first and report T2 separately so work is not hidden after T1.

## Migration Plan

Only the interactive f1-strat route changes. The worker is started lazily, so the first menu remains light. The existing one-shot f1-sim subprocess remains a startup fallback, and direct f1-sim continues to use scripts/run_simulation_cli.py. No stored user data or package mappings migrate.

To roll back the interactive integration, restore the current run_single/run_h2h calls to run_subprocess. Keep the new worker and Qdrant lifecycle code out of the active menu path until separately reviewed; no worker state persists after process exit.

## Open Questions

No behavior decision remains open. The current cold and warm timings, the need for any additional per-agent state reset, and whether a rich-mode process stays healthy after a Qdrant reopen are empirical checks in the tasks below.
