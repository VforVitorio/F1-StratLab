# Execution handoff

Read the proposal, design, delta and current state before starting. Check both worktrees. Never upload radio material or call a model provider. Use local models and private evidence. The coordinator records scope, commands, outcomes and verified worker identities privately. Each review is independent and read-only. On REJECTED, return fixes to the assigned Sol, integrate, rerun and repeat review until APPROVED. Never self-approve or skip a blocked measurement.

## 1. Baseline and labels

- [x] 1.1 GPT-6.2 Sol high. Evidence lead checks src/strategy/eval/nlp.py, alert_llm.py and local label provenance. Recover training IDs, count independent positives, negatives and uncertain clips, freeze splits and reproduce the old confusion matrix.
- [x] 1.2 Coordinator integrates and checks the actual path. Verify no overlap or reused labels. Record missing audio labels. Use existing labels only and report unlabelled replay separately.
- [x] 1.3 GPT-6.3 Astra high challenges the phase evidence and regression controls. Require explicit APPROVED before advancing.

## 2. Recognition and cache

- [x] 2.1 GPT-6.2 Sol high. Transcription lead owns src/nlp/radio_runner.py, src/f1_strat_manager/radio_cache.py and delivery tests. Preserve avg_logprob, no_speech_prob and compression_ratio when available. Distinguish silence, missing audio and retryable failure.
- [x] 2.2 Coordinator integrates and checks the actual path. Run real private cold and warm clips, legacy entries and failed writes. Verify timing and file privacy.
- [x] 2.3 GPT-6.3 Astra high challenges the phase evidence and regression controls. Require explicit APPROVED before advancing.

## 3. Eligibility and routing

- [x] 3.1 GPT-6.2 Sol high. Routing lead owns src/agents/radio_agent.py and src/strategy/inference/no_llm.py. Cover all paths including tool calls. Keep aligned radio records and RCM separation.
- [x] 3.2 Coordinator integrates and checks the actual path. Exercise blank, noise, repeated artifacts, valid short calls and mixed drivers. Trace N28 and N30 activation against the same lap without radio, including independent reasons to activate.
- [x] 3.3 GPT-6.3 Astra high challenges the phase evidence and regression controls. Require explicit APPROVED before advancing.

## 4. Calibration and comparison

- [x] 4.1 GPT-6.2 Sol high. Evaluation lead owns src/strategy/eval/nlp.py and tests/eval/test_nlp_golden.py. Verify production probability mapping, evaluate thresholds on validation only, compare sentiment where the runtime mapping is verified and freeze the candidate. Keep unsupported thresholds disabled.
- [x] 4.2 Coordinator integrates and checks the actual path. Run the frozen candidate on historical test rows once, separately from controlled audio and unlabelled 2025 checks. Report all denominators, false positives and misses before and after. Keep unsupported thresholds disabled.
- [x] 4.3 GPT-6.3 Astra high challenges the phase evidence and regression controls. Require explicit APPROVED before advancing.

## 5. Replay and promotion

- [x] 5.1 GPT-6.2 Sol high. Integration lead owns tests/inference/test_radio_delivery.py, tests/cli/test_radio.py and tests/surfaces/test_pitwall_radio_feed.py. Check Arcade, CLI and Telemetry through actual local consumers.
- [x] 5.2 Coordinator integrates and checks the actual path. Verify warm, cold, rewind, delayed sender, future perturbation and failure cases. Keep 500 common draws and 50 N26 samples when eligible. Inspect tracked files for private material. Require green main and complete evidence before closing #306.
- [x] 5.3 GPT-6.3 Astra high challenges the phase evidence and regression controls. Require explicit APPROVED before advancing.

## 6. Promotion checks

- [x] 6.1 GPT-6.2 Sol high checks cache recovery, warm availability and model provenance in separate scopes.
- [x] 6.2 Coordinator verifies backward reads, late delivery, aggregate output and unchanged replay controls.
- [x] 6.3 GPT-6.3 Astra high independently rechecks the corrections. Require APPROVED before promotion.
