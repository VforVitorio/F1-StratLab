# Read first | PIT 03 | Strategy feature preparation

First verify the approved outcome of verify-race-cache-and-telemetry. Next in order is consolidate-regression-tests, subject to authorization.

On start, resume, compaction, model change or missing marker, reread this file, proposal, design, any delta, openspec/config.yaml and the active routing rules. Check both worktrees, active workers and the private log at .git/pre-tfm-progress.md. Reconcile evidence with the actual diff. Resume at the first unapproved step. Never infer approval from a checkbox.

Begin every execution update and worker prompt with `PIT 03.<phase> <step>` and the real role or status. On lost state use `PIT RECOVER` and pause edits until reconciled. The marker is a reminder, never evidence of review.

Before each dispatch announce the role, model, effort and scope. Use direct subagents in this session only. No nested delegation or separate chats. Log the phase, actual worker IDs, model and effort, owned paths, commands, results, reviewed revision and diff fingerprint, verdict and next step privately. Respect spending and access gates. No paid calls, live inference, external worktrees, user-cache writes, edits to scripts/run_simulation_cli.py or unapproved src/agents edits. No commits, pushes or releases without authorization.

Luna coordinates, integrates and verifies. Never absorb a missing worker's technical assignment. Parallelize disjoint work, serialize shared writes and give the verifier a frozen candidate. If worker identity, evidence or authorization is missing, report BLOCKED. Any change to reviewed behavior invalidates its approval and dependent evidence.

## 1. Profile causal feature construction

- [x] 1.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/agents/race_situation_agent.py, tests/audit/test_race_situation_hardening.py and strategy replay checks.
- [x] 1.2 GPT-6.2 Sol high (`gpt-6.2-sol`) owns reference measurements only, with no product edits. Replay NOR at Lusail without models that call external services. Capture eligible lap inputs, safety-car features, scores, decisions, seeded draw order and per-stage durations. Check state reset across sessions.
- [x] 1.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Independently reproduce the reference, identify confounders and prepare counterexamples for the next phase. Compare sequential and out-of-order replays including repeated and skipped laps, retirements and safety cars.
- [x] 1.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Record revision, inputs, environment, commands, observed baseline and reproducibility limits before candidate edits.
- [x] 1.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 1.6 On REJECTED return fixes to GPT-6.2 Sol high, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.

## 2. Eliminate measured repeated work

- [x] 2.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/agents/race_situation_agent.py, tests/audit/test_race_situation_hardening.py and strategy replay checks.
- [x] 2.2 GPT-6.2 Sol xhigh (`gpt-6.2-sol`) owns the candidate within the stated scope, excluding verifier files. Require specific approval before touching src/agents. Reuse causal aggregates only within a session. Rebuild on seek, correction or restart. Do not expose future laps.
- [x] 2.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Compare sequential and out-of-order replays including repeated and skipped laps, retirements and safety cars. Perturb future rows and prove past features remain identical. Verify specialist outputs, orchestrator inputs and exactly one decision per eligible lap.
- [x] 2.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Keep 500 common Monte Carlo draws, PCG64 seed and consumption order including discarded draws, and separate 50 N26 dropout samples. Require identical seeded results and lower median full-lap time across repeated offline runs.
- [x] 2.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 2.6 On REJECTED return fixes to GPT-6.2 Sol xhigh, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.
