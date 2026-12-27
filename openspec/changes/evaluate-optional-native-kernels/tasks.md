# Read first | PIT 06 | Optional native acceleration

First verify the approved outcome of simplify-backend-data-access. Stop after review.

On start, resume, compaction, model change or missing marker, reread this file, proposal, design, any delta, openspec/config.yaml and the active routing rules. Check both worktrees, active workers and the private log at .git/pre-tfm-progress.md. Reconcile evidence with the actual diff. Resume at the first unapproved step. Never infer approval from a checkbox.

Begin every execution update and worker prompt with `PIT 06.<phase> <step>` and the real role or status. On lost state use `PIT RECOVER` and pause edits until reconciled. The marker is a reminder, never evidence of review.

Before each dispatch announce the role, model, effort and scope. Use direct subagents in this session only. No nested delegation or separate chats. Log the phase, actual worker IDs, model and effort, owned paths, commands, results, reviewed revision and diff fingerprint, verdict and next step privately. Respect spending and access gates. No paid calls, live inference, external worktrees, user-cache writes, edits to scripts/run_simulation_cli.py or unapproved src/agents edits. No commits, pushes or releases without authorization.

Luna coordinates, integrates and verifies. Never absorb a missing worker's technical assignment. Parallelize disjoint work, serialize shared writes and give the verifier a frozen candidate. If worker identity, evidence or authorization is missing, report BLOCKED. Any change to reviewed behavior invalidates its approval and dependent evidence.

## 1. Decide whether to stop

- [x] 1.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/arcade/data.py for profiling only and local experimental benchmarks.
- [x] 1.2 GPT-6.2 Sol high (`gpt-6.2-sol`) owns reference measurements only, with no product edits. After all prior work, profile the remaining real wall time. Bound potential savings by the measured CPU fraction. Record a minimum worthwhile end-to-end gain before any trial. Default to stopping if no meaningful candidate remains.
- [x] 1.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Independently bound the possible savings using the current production profile. Do not start a trial.
- [x] 1.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Record revision, inputs, environment, commands, observed baseline and reproducibility limits before candidate edits.
- [x] 1.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 1.6 On REJECTED return fixes to GPT-6.2 Sol high, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.

## 2. Confirm the stop decision or review the experiment

- [x] 2.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/arcade/data.py for profiling only and local experimental benchmarks.
- [x] 2.2 GPT-6.2 Sol xhigh (`gpt-6.2-sol`) owns the candidate within the stated scope, excluding verifier files. If phase 1 approved stopping, close the record without implementation. Otherwise use a separate experimental branch to compare optimized Python and NumPy against a small Rust Anything assisted Rust or C++ prototype. Review tool provenance and privacy before use. Keep recordings private and measure conversion, allocation and startup.
- [x] 2.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. For a stop decision independently verify the savings bound only. For a trial, replay real arrays including ties, clipping, non-contiguous inputs, empty values and precision boundaries. Compare complete outputs bytewise and run isolated end-to-end trials with and without acceleration.
- [x] 2.4 GPT-6 Luna xhigh checks the recorded bound for a no-go or reruns the candidate for a trial. Record the final decision. Never mandate a compiler or change public installation. Any shipping decision needs a separate approved spec with wheels, platform matrix, Python fallback and rollback.
- [x] 2.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 2.6 On REJECTED return fixes to GPT-6.2 Sol xhigh, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.
