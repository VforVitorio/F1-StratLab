# Tasks

## 0. OpenSpec baseline

- [x] 0.1 Archive the complete #235 change and sync its additive strategy-cli-execution spec to the main spec tree. Verify the archived path and the new capability spec before defining #237's delta.

## 1. Baseline and local-store lifecycle

- [x] 1.1 Capture the current one-shot baseline for local Melbourne 2025 Single Driver and H2H runs. Record the command, provider, radio source, model/cache state, process wall time, T0/T1/T2 where observable, exit status, Python version, machine and memory in review/worker-startup.md. Make no live provider calls.
- [x] 1.2 Add failing tests against a real temporary Qdrant store for lock release, second-process open/query, same-retriever reopen, encoder retention, transient external lock contention, and cleanup after partial initialization or incompatible reopen.
- [x] 1.3 Implement an idempotent RagRetriever close/reopen lifecycle that releases only QdrantClient, retains the encoder and revalidates collection, vector size and manifest on reopen. Treat the known external-lock signature as transient N30 degradation; mark partial initialization, incompatible reopen and close failures unhealthy so the worker retires. Pass task 1.2.

## 2. Worker tests and implementation

- [x] 2.1 Add failing Windows spawn tests for both `python scripts/f1_cli.py` and the installed `f1-strat` entry point, READY timeout/cancellation, request correlation, same-provider PID reuse, provider replacement, child death, bounded shutdown, startup fallback, a live silent child before and after ACCEPTED, an incomplete Pipe frame, progress timeout reset and the no-replay boundary after the parent begins sending RUN.
- [x] 2.2 Add failing child-process provider tests that preserve real provider resolution, agent factories, ChatOpenAI constructors and routing. Intercept only outbound HTTPX transport in every worker and fallback child, return deterministic responses, block DNS and all socket traffic including loopback, and use dummy credentials.
- [x] 2.3 Add failing result tests for prewarm success/failure, radio-corpus counts, lap status counts, process status, partial results after a late run exception, resource construction counts before/after T1 and timing markers. Verify status 0 with ERROR, DNF or INCOMPLETE rows is never reported as a clean run. Drive a fatal Qdrant initialization/reopen failure through lap-level ERROR conversion and assert the worker result remains unhealthy and the parent retires it without replay.
- [x] 2.4 Implement the import-safe spawn worker and private Pipe protocol with READY, RUN, ACCEPTED, PROGRESS, RESULT, FAILED and STOP, finite READY and no-progress deadlines, request IDs, process-sentinel monitoring and bounded Pipe reads that cannot block on a partial frame. Fall back only before RUN sending starts; after that boundary terminate a stalled worker and never replay. Verify tasks 2.1 and 2.2.
- [x] 2.5 Add structured diagnostics to the modular one-run path and worker result. Keep prewarm best-effort while exposing its outcome; preserve run_cli's integer return contract for standalone use. Verify task 2.3.

## 3. Wizard integration

- [x] 3.1 Add failing tests proving that quitting before a run and invalid or unsupported selections create no worker process or load heavy models, and that valid selections finish the existing 2025 preflight before worker startup.
- [x] 3.2 Add failing picker tests for missing, unreadable and empty data, a corrected parquet at the same path, cache invalidation when the file changes, and GP A → GP B → GP A. Verify `f1-strat` and f1-sim preflight use one canonical `scripts.cli.pickers` module and successful unchanged data stays cached.
- [x] 3.3 Add real-handler parity and cleanup tests for Single Driver and H2H, including provider selection, GP/driver/team/rival/lap choices, fresh per-run state, history, counters, summary, Rich output and exit status across a sequence that changes race, rival and safety-car state. Cover provider changes, Ctrl+C, menu exit and child cleanup.
- [x] 3.4 Integrate the worker in the two interactive handlers. Keep the provider picker and one active provider per worker; preserve the standalone f1-sim path, console-script mappings and scripts/run_simulation_cli.py unchanged. Verify tasks 3.1-3.3.
- [x] 3.5 Verify that failed startup uses one reported fallback, distinguish a fallback launch failure from a process exit, failures after RUN begins are not replayed, and Ctrl+C/provider change/menu exit leave no child process, altered terminal state or Qdrant lock. A fallback exit code alone must not be presented as proof of a clean lap result; DNF and INCOMPLETE outcomes must not produce an all-OK summary.
- [x] 3.6 Update scripts/cli/README.md, scripts/README.md, src/rag/README.md, documents/dev_docs/simulation-guide.md, docs/pages/arcade-strategy-pipeline.md, docs/pages/getting-started.md, CONTRIBUTING.md and INSTALL.md with the worker lifecycle, provider transitions, fallback boundary and independent Qdrant-client/encoder lifetimes.

## 4. Real-path parity and performance

- [x] 4.1 Run the actual f1-strat handlers with local Melbourne 2025 data and the real local radio corpus for Single Driver and H2H, then another GP/driver and a return to Melbourne. At the agent boundary, compare the consumed session, radio, race-control and decision-memory inputs as well as decisions, rendered rows, ordered history, counters, summaries and exit status with separate one-shot runs.
- [x] 4.2 With the worker alive after a RAG-enabled request, open and query the same Qdrant directory from another process. Run another RAG request through the original worker and verify retrieval succeeds with the original encoder instance.
- [x] 4.3 For no-LLM, OpenAI and LM Studio selections, record one cold run and five consecutive same-provider warm runs. Rich profiles use the deterministic HTTPX transport from task 2.2. Record the expected local radio-corpus counts. Count model/client resource constructions before and after T1 and verify compatible resources are reused across all warm runs, not merely that the PID stays constant. Verify the T0-to-T1 median is at most five seconds for each selection.
- [x] 4.4 Invalidate warm samples with missing or wrong recommendations, `ERROR`/`DNF`/`INCOMPLETE` rows, prewarm failure, fallback, provider mismatch, changed PID, unexpected radio-corpus degradation or any required resource reconstruction during the warm request. Report every discarded attempt and cause. Record resource constructions before and after T1, the actual T1 immediately before `run_lap`, T2 only after a valid recommendation is rendered, plus median/worst, transitions, RSS/VRAM, runtime and cache/data conditions.
- [x] 4.5 Prune the touched CLI/RAG test areas using the anti-pattern checklist. Run focused tests, the relevant full test suite, Ruff, formatting, typecheck and strict OpenSpec validation. Demonstrate that regression guards fail against the old behavior before accepting them; remove only assertions that cannot fail on the behavior they name.

## 5. Documentation, independent review and archive

- [x] 5.1 Run documentation-review against CONTRIBUTING.md, INSTALL.md, docs/pages/arcade-strategy-pipeline.md, docs/pages/getting-started.md, documents/dev_docs/simulation-guide.md, scripts/README.md, scripts/cli/README.md and src/rag/README.md. Check claims against the implementation and verify local links.
- [x] 5.2 Complete an independent adversarial audit of the final code and recorded real-path evidence. Resolve blocking findings and rerun affected checks.
- [x] 5.3 Link the approved OpenSpec change from #237 and the development PR. Archive the completed change and verify the updated strategy-cli-execution and strategy-cli-season-support main specs.

## Workflow follow-up

- Open a short-lived PR to dev and merge only after its CI and template validation are green.
- Promote dev to main with the promotion template. Merge only after all main checks are green.
- Close #237 and reconcile #232, Project and milestone #20 after main verification.
