# Read first | PIT 01 | Arcade cold loading

Start here after explicit apply approval. Next in order is verify-race-cache-and-telemetry, subject to authorization.

On start, resume, compaction, model change or missing marker, reread this file, proposal, design, any delta, openspec/config.yaml and the active routing rules. Check both worktrees, active workers and the private log at .git/pre-tfm-progress.md. Reconcile evidence with the actual diff. Resume at the first unapproved step. Never infer approval from a checkbox.

Begin every execution update and worker prompt with `PIT 01.<phase> <step>` and the real role or status. On lost state use `PIT RECOVER` and pause edits until reconciled. The marker is a reminder, never evidence of review.

Before each dispatch announce the role, model, effort and scope. Use direct subagents in this session only. No nested delegation or separate chats. Log the phase, actual worker IDs, model and effort, owned paths, commands, results, reviewed revision and diff fingerprint, verdict and next step privately. Respect spending and access gates. No paid calls, live inference, external worktrees, user-cache writes, edits to scripts/run_simulation_cli.py or unapproved src/agents edits. No commits, pushes or releases without authorization.

Luna coordinates, integrates and verifies. Never absorb a missing worker's technical assignment. Parallelize disjoint work, serialize shared writes and give the verifier a frozen candidate. If worker identity, evidence or authorization is missing, report BLOCKED. Any change to reviewed behavior invalidates its approval and dependent evidence.

## 1. Capture cold and warm reference sessions

- [x] 1.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/arcade/data.py, src/arcade/prepare.py and tests/surfaces.
- [x] 1.2 GPT-6.2 Sol high (`gpt-6.2-sol`) owns reference measurements only, with no product edits. Use one harness on 2025 rounds 23, 1 and 3, with an immutable fixed FastF1 snapshot and isolated empty Arcade caches. Record at least three serial cold Arcade-cache misses per circuit and a warm hit. Capture copied/original snapshot hashes, sizes and mtimes before and after, all 12 pre-resampling arrays by driver including order and multiplicity, all 14 final channels and metadata, wall time, CPU and peak RSS.
- [x] 1.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks only. Independently reproduce and directly compare the 12 pre-resampling arrays and all 14 final channels by dtype, shape and exact bytes, plus metadata and totals for every driver. Exercise shared/duplicate and zero-width boundaries, overlaps, gaps, red flags, retirements, missing channels, ties, NaT and invalid times. Keep all work read-only and isolated.
- [x] 1.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same verified snapshot. Instrument actual network-denial events rather than reporting a constant. Confirm source and copy hashes/sizes/mtimes before and after and that no user cache changed. Record revision, inputs, environment, exact commands, outputs and reproducibility limits before candidate edits.
- [x] 1.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 1.6 On REJECTED return fixes to GPT-6.2 Sol high, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.

## 2. Batch interpolation and verify playback

- [x] 2.1 GPT-6 Luna xhigh (`gpt-6-luna`) checks scope, authorization and current worker status. Dispatch both Sol roles before technical work. Scope covers src/arcade/data.py, src/arcade/prepare.py and tests/surfaces.
- [x] 2.2 GPT-6.2 Sol xhigh (`gpt-6.2-sol`) owns the candidate within the stated scope, excluding verifier files. Check each original LapStartTime and Time dtype before combining boundary arrays. Mixed timedelta resolutions must use the original path unless exact raw parity is proven. Merge unique valid edges once per driver at original frequency, select inclusive sorted windows, and preserve every sample's order and multiplicity. Keep the existing path for all ambiguous inputs.
- [x] 2.3 Separate GPT-6.2 Sol high (`gpt-6.2-sol`) owns independent checks and isolated benchmarks only. Compare raw arrays by dtype, shape and exact bytes, all 14 final channels and metadata for every driver. Exercise shared and duplicate boundaries, zero-width laps, overlap, gaps, red flags, retirements, missing channels, ties, NaT, invalid times, and mixed-resolution LapStartTime and Time independently. Launch Arcade offline and inspect Qatar playback, seek and lap changes.
- [x] 2.4 GPT-6 Luna xhigh integrates and reruns the real path and focused checks against the same snapshot. Alternate at least three serial pairs per circuit on the same host. Require lower median cold load on each, report spread and warm hits. Reject any output drift or repeatable warm regression. Keep cache version unchanged for identical data.
- [x] 2.5 Independent GPT-6.3 Astra high (`gpt-6.3-astra`) reviews read-only. Verify actual model identity. Require APPROVED or REJECTED with file and line evidence, failures attempted, commands and remaining risks.
- [x] 2.6 On REJECTED return fixes to GPT-6.2 Sol xhigh, repeat independent Sol high checks and Luna xhigh verification, then repeat GPT-6.3 Astra high review until APPROVED or BLOCKED. Record explicit APPROVED for this exact phase before advancing. No self-approval.
