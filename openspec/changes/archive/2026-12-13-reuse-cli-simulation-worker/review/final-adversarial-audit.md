# Final adversarial audit of #237

Base 4f96dcc8, including the uncommitted worker, RAG lifecycle, tests and review captures. The scope is offline. No live model or network requests. Findings and verdict follow the checklist in the order of verification.

## Claims under review

- A. The original issue and OpenSpec acceptance match the shipped entry points, selection validation and worker behavior.
- B. Partial messages, startup deadlines, provider changes and interruptions cannot replay requests or leak children.
- C. Non-Pydantic input, race changes and cache invalidation preserve independent state and parity.
- D. A fatal Qdrant failure survives lap conversion, releases the store and retires the worker.
- E. The harness observes actual loads, including Whisper, validates recommendations and prevents external requests in every interpreter.
- F. The captured matrix demonstrates five valid warm samples per provider, accurate timings and repeatable output.
- G. The claimed test, lint, type and specification checks have traceable evidence.

## First pass through the evidence

Read the locally captured full GitHub issue body for issue 237 (issue ID 4814409680), including both rich-provider transition directions, rich to offline, actual resource reuse and the one-shot comparison. The stored issue had the fatal lap-conversion requirement. No live tracker lookup. Compared the working tree with 4f96dcc8 and read the untracked worker, tests, proposal, design, tasks and both deltas.

**F. Confirmed arithmetic, limited interpretation.** Parsed each RESULT in review/worker_matrix_captured.log:54-993 independently of WARM_SUMMARY. Each of the 18 blocks contains two actual INTE history rows with STAY_OUT, one all-OK summary and a corpus/14r·90rcm line. Each result had two OK laps, status 0, healthy worker, successful prewarm, no fallback, [14,90] and an unchanged PID within its group. Five warm medians/worst T0 to T1 in seconds were 3.603/3.851, 3.816/3.997 and 3.941/4.086 for offline, OpenAI and LM Studio. T0 to T2 medians were 3.858, 4.083 and 4.236. RSS increased by 32.4, 44.4 and 83.8 MiB from cold to last warm run. Six observations do not establish a leak or a plateau. The 112 entries in review/worker_http_log_final3.jsonl:1-112 split 56 per endpoint, each with 42 subagent and 14 orchestrator requests. That file covers the extra transition sequence too. There is no per-request ID or PID in those entries (review/sitecustomize.py:38-43). No standalone network-event file was present. A missing file by itself cannot distinguish zero events from a disabled logger.

**G. Confirmed historical command outputs.** The local command transcript includes 195 passed / 3 skipped CLI, 69 / 1 RAG, 1520 / 363 fast with 227 warnings, scoped Ruff success and 47 formatted files, mypy success on four files and a valid reuse-cli-simulation-worker change. I did not repeat the broad suites. The Ubuntu workflow (.github/workflows/ci.yml:218) excludes data tests and tests/cli/test_worker.py:23 skips its module outside Windows. Those totals cannot establish every integration claim.

## P1. The provider evidence cannot detect an offline client construction

In tests/cli/provider_probe.py:121-140 the no-LLM branch only prewarms. Only the rich branch installs the constructor observer. An offline constructor that made no request would still produce an empty constructors list and satisfy tests/cli/test_worker_provider_transports.py:91-96. The three children in provider_probe.py:177-188 are independent, with no switch through the worker. The only recorded transition sequence (review/worker_matrix_captured.log:1160) is offline to OpenAI to LM Studio. Neither LM Studio to OpenAI nor rich to offline is demonstrated with instrumented inference as required by design.md:89. The protocol test uses a replacement simulation (tests/cli/test_worker.py:31-67). The fallback child test at tests/cli/test_worker.py:262-343 exercises real guard inheritance with a synthetic HTTPX probe, not the PMV route. The test data root is hard-coded two parents above ROOT in tests/cli/test_worker_provider_transports.py:16, so it will also skip a normal checkout with data at ROOT/data.

## P1. The cross-race oracle shares the implementation and discards the terminal

Task 4.1 (tasks.md:32) is marked done. tests/cli/test_worker_state_isolation.py:20-30 invokes the same run_simulation_result as the worker for its fresh reference, throws away the console stream and compares only selected result fields at lines 59-68 and 104-109. This is useful for detecting process carryover, but a common regression in a printed row, summary, omitted input or recommendation passes both sides. The selection sequence at lines 125-131 is real; it never compares the original f1-sim PMV output or asserts which safety-car state was consumed. scripts/cli/laps.py:143-148 hashes the inputs before run_lap, excluding race.laps_df and the values actually read by the agents. The matrix log covers only Melbourne NOR laps 5-6. The baseline at review/worker-startup.md:20-21 contains only aggregate results for Melbourne. Neither covers that missing comparison for the return sequence.


### Progress checkpoint

Checked A, E, F and G against the captured issue, OpenSpec, diff and tests. Recounted all 18 samples, rendered rows, 112 HTTP records and historical check totals. The five-run medians are correct. Two blocking gaps remain in the evidence so far: the offline constructor counter is inactive and the fresh reference uses the candidate without comparing printed output. Remaining focused probes cover worker deadlines/replay/cleanup, state and cache behavior, fatal store propagation and the completeness of resource counts. Scope stays within #237.


## Final gate

| Claim | Verdict | Evidence and remaining gap |
|---|---|---|
| A. Issue and OpenSpec acceptance | REFUTED | The public PMV and mappings have no diff. The wizard validates before dispatch (scripts/cli/runner.py:103-117). The full acceptance claim fails on the provider and parity gaps below, despite tasks.md:16,25,32 being checked. |
| B. Bounded dispatch, no replay and cleanup | UNVERIFIED | scripts/cli/worker.py:253-262,303-320 separates startup fallback from dispatch. My real Pipe probe rejected a wrong ID, pre-acknowledgement progress and wrong PID. A silent accepted request timed out in 0.156 s with a 0.15 s budget and left only MainThread. tests/cli/test_worker.py:429-441 substitutes a blocked recv, so an actual partial frame and OS cleanup were not independently demonstrated. The fallback can reach both interrupt printers (scripts/run_simulation_cli.py:2246-2250 and scripts/f1_cli.py:160-165). Duplicate output was not reproduced. |
| C. State, cache and output parity | REFUTED | P1 for the missing independent output comparison described above. P2 for non-Pydantic fingerprints: scripts/cli/laps.py:55-72 falls back to default string conversion for slotted objects. An offline probe produced different hashes for equal slotted states and the same hash after mutating safety-car state in place. Mixed integer/string keys raised TypeError before inference (lines 144-153). Ordinary dict changes were detected. No failure was demonstrated for the actual Pydantic race model. Picker tests cover repair and GP changes (tests/cli/test_picker_data_cache.py:39-72). |
| D. Fatal store failure through lap conversion and retirement | UNVERIFIED | P2 evidence gap. src/rag/retriever.py:281-317,660-665 latches failed storage, scripts/cli/simulate.py:251-252 propagates it and scripts/cli/worker.py:318-320 retires the child. tests/cli/test_simulate.py:394-413 independently injects an engine exception and a false cleanup result. It cannot catch a broken connection between those two events. tests/cli/test_worker_rag_integration.py:193-210 covers the successful two-process handoff. No actual fatal-path defect established. |
| E. Provider isolation and resource inventory | REFUTED | P1. Besides the inactive offline counter, scripts/cli/simulate.py:19-51 tracks selected identities. Replacing the radio client (src/agents/radio_agent.py:795-835), RAG agent (src/agents/rag_agent.py:176-225) and loading the underlying Whisper model (src/nlp/radio_runner.py:115-132) in an in-memory inventory probe reported only zeros. The Whisper wrapper is tracked, its model is not. Cached transcripts in this matrix did not exercise a Whisper load. |
| F. Five fully validated warm samples per provider | UNVERIFIED | Timing arithmetic, rendered rows, stable PIDs and the 112 HTTP records are confirmed above. review/measure_worker_rich_temp.py:42-49 starts timing after command construction, whereas scripts/cli/runner.py:193-213 starts at provider confirmation. More importantly the inventory blind spots in E prevent confirming all required resources were reused. review/sitecustomize.py:31-43,65-67 logs blocked attempts conditionally. Zero events were reported, but the capture alone cannot prove guard activation in each child. |
| G. Reported command outcomes | CONFIRMED | The local historical outputs matched all reported totals, scoped formatting, lint, mypy and OpenSpec results. See the first pass and the suite exclusions at .github/workflows/ci.yml:218 and tests/cli/test_worker.py:23. This is evidence of those executions, not a fresh run or a green remote CI claim. |

### Required fixes in priority order

1. Instrument constructor and request counts before selecting the profile. Drive both rich transitions and rich to offline through the real worker. Attribute guard and transport records to each run and correct the ordinary checkout data path.
2. Compare the real wizard sequence with independently captured one-shot PMV rows, summaries and consumed race inputs. Include a verified safety-car change and return to the original race.
3. Observe actual resource loads, including radio, RAG and Whisper weights. Repeat the timed sequence from the handler boundary with the corrected observers.
4. Exercise a genuine failed store reopen through lap conversion and child retirement. Keep diagnostic serialization from turning eligible laps into errors and cover the remaining interruption and partial-read cases.

### What resisted the probes

I could not produce an accepted mismatched reply, extend the silent request beyond its polling tolerance, find an automatic post-send replay path, or refute the reported medians and visible STAY_OUT rows. The Qdrant happy-path test uses a real independent reader and checks the retained encoder. No live model or network calls were made.

**Verdict: HOLD.** The current evidence does not meet #237's provider, resource-reuse and independent parity requirements. The benchmark numbers themselves are credible for the recorded path. No product, test, task, issue or other documentation was modified by this review.


## Recheck after fixes

### Claims and probes

- [ ] 1. Provider observability, transitions and fallback-child network guard with PID attribution.
- [ ] 2. Actual f1-strat versus independent protected PMV comparison, including rendered output, agent inputs, safety-car state and return-to-Melbourne sequence.
- [ ] 3. Radio, RAG, Whisper wrapper/model and per-agent resource construction counts around T1.
- [ ] 4. Slot/mixed-key fingerprint behavior and fatal Qdrant path through lap conversion and worker retirement.
- [ ] 5. Actual partial Pipe framing, fallback interruption cleanup and post-RUN no-replay.
- [ ] 6. Timing origin, five valid warm samples per provider, exact recommendations and guard-log completeness.
- [ ] 7. Final task reports, docs and claimed focused/full test command outputs.

This section rechecks the prior HOLD against the current worktree. The original HOLD record above remains intact. No live model or network calls.

### Checkpoint 1: focused probes

Passed 11 focused tests in 78.73 s using the repository Python 3.11 environment with Hugging Face and application offline flags. Coverage included spawned OpenAI/LM Studio/no-LLM clients, an explicitly observed ChatOpenAI construction in no-LLM, DNS and loopback guards, slot and mixed-key fingerprints, Whisper wrapper versus loaded-model inventory, radio/RAG client snapshots, a real partial Pipe frame, fallback interruption child cleanup, post-send no-replay, and an incompatible real Qdrant reopen routed through lap errors to worker retirement. No live model or network call occurred. The parity sequence and full measurement smoke remain to be independently executed.

## Final recheck

This review compares claims A through G with the current source, permanent tests and recorded offline runs. The earlier HOLD, findings and references to temporary logs or scripts are historical and superseded by the post-fix sections below. Retained evidence is `review/worker-startup.md` and permanent tests under `tests/cli/offline_probe`.

| Claim | Status | Evidence |
|---|---|---|
| C. State and output parity | RESOLVED | Four handler runs in one PID matched three distinct spawned, hash-checked PMV baselines. The observer records the featured frame, lap inputs, history, decisions and safety car. Melbourne changed from inactive to active on lap 34, stayed active on 35, then Shanghai started clear. Returning to Melbourne reproduced the first capture. See `tests/cli/test_worker_state_isolation.py:44-63,92-125,149,174-219` and rendered rows and summary in `tests/cli/pmv_baseline.py:273-302`. |
| D. Fatal store reopen | RESOLVED | With an injected lap adapter and lightweight encoder, real Qdrant reopened successfully, then rejected a replacement collection of dimension 2. Three lap errors survived exit 0. The unhealthy child exited without replay and the store reopened externally. See `tests/cli/test_worker_rag_integration.py:42-60,205-239` and `scripts/cli/simulate.py:277`. |
| A. Entry points and validation | RESOLVED | The PMV SHA-256 matches `tests/cli/pmv_baseline.py:28`. Neither it nor `pyproject.toml:127-128` differs from origin/dev. Both handlers preflight before dispatch at `scripts/cli/runner.py:103-117,213,273`. Standalone execution still calls the PMV at `scripts/f1_sim.py:378-379`. |
| B. Bounded dispatch and cleanup | RESOLVED | The fallback precedes dispatch. Partial frames, interrupted waits and failed sends exercise real children at `tests/cli/test_worker.py:98-106,265-294,480-542`. See `scripts/cli/worker.py:144-201,253-262,307-320,350-380`. |
| E. Provider and resource evidence | RESOLVED | The permanent guard resides at `tests/cli/offline_probe/sitecustomize.py`, outside the archived OpenSpec change. The provider and fallback tests use that stable path and verify guard activation in child processes. Real constructor and resource observations, including the separate Whisper wrapper/model snapshots, are retained in `tests/cli/provider_probe.py:137-160`, `tests/cli/test_simulate.py:227-275`, and `review/worker-startup.md:53-74`. All 15 warm requests reported zero resource constructions. Cached transcripts meant Whisper weights were not loaded in the timing matrix. |
| F. Matrix and offline accounting | RESOLVED | T0 follows selection before command construction, T1 precedes inference and T2 follows rendering (`scripts/cli/runner.py:193-205,242-264`, `scripts/cli/laps.py:161-163`, `scripts/cli/simulate.py:197,258-259`). The retained report records five warm samples per provider, their medians and exact terminal decisions (`review/worker-startup.md:35-45`). T0–T1 medians were 2.747, 2.571 and 2.562 s. |
| G. Reported checks | RESOLVED | After moving the guard, `tests/cli/test_worker.py` and `tests/cli/test_worker_provider_transports.py` passed 25 tests. The fast CI suite passed 1,526 with 363 deselected. Repository-wide Ruff check and format passed across 546 files, as did `mypy src/rag` and strict OpenSpec validation. The 32 exploratory mypy diagnostics were independently reproduced exactly on `origin/dev` and fall outside the configured check at `.github/workflows/ci.yml:321`. |

`review/worker-startup.md:41-43,53-74,82-93` records No-LLM → OpenAI → LM Studio → OpenAI → No-LLM in five PIDs, plus the parent and guarded PMV fallback. References in the earlier report to temporary measurement scripts and logs describe historical evidence from the audit. Those files were removed. The retained evidence is `worker-startup.md` and permanent tests, including `tests/cli/offline_probe`.

### Historical findings from the first pass

The original HOLD, P1/P3 findings, and references below to temporary logs and scripts record the state before the fixes. The post-fix results later in this report supersede them.

1. **P1. Archive removes the permanent test's network guard.** The first pass found that the guard lived under the OpenSpec change and would disappear on archive. The guard has since moved to `tests/cli/offline_probe/sitecustomize.py`, and the focused tests passed after the move.
2. **P3. Untracked scratch file.** The first pass found `review/_rich_run_temp.py` and Ruff errors in that obsolete script. It and the temporary measurement harness, logs, and review hook have since been removed. Repository-wide Ruff check and format pass on 546 files.

### What resisted the recheck

The slot and mixed-key regressions now distinguish changed state while ignoring insertion order (`scripts/cli/laps.py:57-88`, `tests/cli/test_laps.py:161-188`). I could not reproduce a leaked fallback when injecting KeyboardInterrupt during the actual virtual-environment launcher wait. Both launcher and Python child were gone within 350 ms. No live model or network requests were made.

**Historical first-pass verdict HOLD.** This was superseded by the post-fix PASS below.

## Post-fix recheck of P1 and P3

- **P1 RESOLVED.** A fresh interpreter loaded `tests/cli/offline_probe/sitecustomize.py` with no OpenSpec directory on its import path. Archiving the change leaves that helper in place. Both test modules set its path and evidence directory and check child PIDs (`tests/cli/test_worker.py:26,318-322,376-381`, `tests/cli/test_worker_provider_transports.py:17,69-84,103-104,171-180`). The helper installs the guards before recording readiness and exits on setup failure (lines 80-100,142-157).
- **P3 RESOLVED.** Only the two Markdown reports remain under `review/`. `worker-startup.md:99` points to the permanent helper. Repository-wide Ruff check and format passed across 546 files.

The 25 focused tests, fast suite (1,526 passed, 363 deselected), repository-wide Ruff check and format across 546 files, `mypy src/rag`, and strict OpenSpec validation passed after the path move. No network or model calls.

**PASS.** This supersedes the historical first-pass HOLD and findings. Keep the permanent guard under `tests/cli/offline_probe` when archiving OpenSpec.
