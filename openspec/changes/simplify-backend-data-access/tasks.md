# Read first | PIT 05 | Backend data access

First verify the approved outcome of consolidate-regression-tests. Next in order is evaluate-optional-native-kernels, subject to authorization.

On start, resume, compaction, model change or missing marker, reread this file, proposal, design, any delta, openspec/config.yaml and the active routing rules. Check both worktrees, active workers and the private log at .git/pre-tfm-progress.md. Reconcile evidence with the actual diff. Resume at the first unapproved step. Never infer approval from a checkbox.

Begin every execution update and worker prompt with `PIT 05.<phase> <step>` and the real role or status. On lost state use `PIT RECOVER` and pause edits until reconciled. The marker is a reminder, never evidence of review.

Before each dispatch announce the role, model, effort and scope. Use direct subagents in this session only. No nested delegation or separate chats. Log the phase, actual worker IDs, model and effort, owned paths, commands, results, reviewed revision and diff fingerprint, verdict and next step privately. Respect spending and access gates. No paid calls, live inference, external worktrees, user-cache writes, edits to scripts/run_simulation_cli.py or unapproved src/agents edits. No commits, pushes or releases without authorization.

Luna coordinates, integrates and verifies. Never absorb a missing worker's technical assignment. Parallelize disjoint work, serialize shared writes and give the verifier a frozen candidate. If worker identity, evidence or authorization is missing, report BLOCKED. Any change to reviewed behavior invalidates its approval and dependent evidence.

## 1. Trace ownership and data flow

- [x] 1.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/f1_strat_manager/laps_augment.py, src/telemetry/backend/utils/laps_cache.py and consuming endpoints.
- [x] 1.2 GPT-6.2 Sol high (`gpt-6.2-sol`) owns reference measurements only, with no product edits. Trace year and round from callers through loaders, caches, DataFrames and response encoding. Identify duplicate conversions and blocking calls. Record owners, call sites and real request timings.
- [x] 1.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Independently reproduce the reference, identify confounders and prepare counterexamples for the next phase. Replay CLI and HTTP consumers with cold and warm caches, concurrent requests, empty inputs and failures.
- [x] 1.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Record revision, inputs, environment, commands, observed baseline and reproducibility limits before candidate edits.
- [x] 1.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 1.6 On REJECTED return fixes to GPT-6.2 Sol high, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.

## 2. Simplify the smallest shared operation

- [x] 2.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/f1_strat_manager/laps_augment.py, src/telemetry/backend/utils/laps_cache.py and consuming endpoints.
- [x] 2.2 GPT-6.2 Sol high (`gpt-6.2-sol`) owns the candidate within the stated scope, excluding verifier files. Prefer an existing loader or a pure function. Avoid a DAO without distinct storage behavior and a broker without measured delivery needs. Keep submodule and parent edits separate.
- [x] 2.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Replay CLI and HTTP consumers with cold and warm caches, concurrent requests, empty inputs and failures. Compare schemas, status, ordering, null handling, mutation isolation, cancellation and timing.
- [x] 2.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Require less duplication with unchanged outputs and no reproducible latency or memory regression. Retain the current structure if no concrete simplification survives review.
- [x] 2.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 2.6 On REJECTED return fixes to GPT-6.2 Sol high, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.
