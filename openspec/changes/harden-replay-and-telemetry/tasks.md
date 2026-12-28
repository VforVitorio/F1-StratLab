# Execution handoff

The five batches follow the approved issue order. Use the existing checkout. Before each phase check both worktrees, inputs, worker status and the private execution log. Use local models only. Do not edit the historical simulation CLI or include unrelated changes. Record the revision, commands and outcomes privately. Close issues only after verifying main.

## 1. Causal inputs

- [x] 1.1 GPT-6.2 Sol high owns N26 and N27 input boundaries and regression tests. Work in order on F1 #1526, F1 #1527. Reproduce each failure or cost before editing.
- [x] 1.1a GPT-6.2 Sol xhigh isolates decision-time stint repairs (#1538) and weather, race distance and stint observations (#1539). Keep retrospective data separate.
- [x] 1.1b GPT-6.2 Sol xhigh limits pace medians (#1540), pit labels and stop references (#1541) to prior evidence. Check early queries without any prior rows.
- [x] 1.1c GPT-6.2 Sol xhigh verifies that Telemetry HTTP and MCP adapters pass the same bounded observations and known race metadata (#265).
- [x] 1.2 GPT-6 Luna xhigh coordinates independent checks and integration. Compare prefix, full and perturbed futures, scores and actions across seeks, corrections, retirements and restarts. Check 500 common draws and separate 50-sample dropout. Quantify replay drift.
- [x] 1.3 GPT-6.3 Astra high independently reviews the exact diff, executed evidence and remaining risks. Require APPROVED. On REJECTED, return fixes to Sol, rerun verification and repeat independent review before continuing.

## 2. Replay readiness

- [x] 2.1 GPT-6.2 Sol high owns Arcade replay loader, prefetch, tests and usage text. Work in order on F1 #1529, F1 #1535. Reproduce each failure or cost before editing.
- [x] 2.2 GPT-6 Luna xhigh coordinates independent checks and integration. Exercise fresh, valid, mismatched and unavailable sources, an explicit refresh, failure recovery and skip reporting on private files.
- [x] 2.3 GPT-6.3 Astra high independently reviews the exact diff, executed evidence and remaining risks. Require APPROVED. On REJECTED, return fixes to Sol, rerun verification and repeat independent review before continuing.

## 3. Race data

- [x] 3.1 GPT-6.2 Sol high owns shared lap augmentation, backend lap cache, race-data endpoint and tests. Work in order on Telemetry #259, Telemetry #260, Telemetry #261. Reproduce each failure or cost before editing.
- [x] 3.2 GPT-6 Luna xhigh coordinates independent checks and integration. Verify complete and filtered responses, partial timing, failures, write isolation, per-year parallelism, same-year sharing, cancellation and refresh ordering.
- [x] 3.3 GPT-6.3 Astra high independently reviews the exact diff, executed evidence and remaining risks. Require APPROVED. On REJECTED, return fixes to Sol, rerun verification and repeat independent review before continuing.

## 4. Stable regression checks

- [x] 4.1 GPT-6.2 Sol high owns PITWALL smoke scenario and Telemetry fastest-lap tests. Work in order on F1 #1536, Telemetry #257. Reproduce each failure or cost before editing.
- [x] 4.2 GPT-6 Luna xhigh coordinates independent checks and integration. Repeat visible and accessible transitions, reject injected stale labels and check genuine domain failures and valid laps in both environments.
- [x] 4.3 GPT-6.3 Astra high independently reviews the exact diff, executed evidence and remaining risks. Require APPROVED. On REJECTED, return fixes to Sol, rerun verification and repeat independent review before continuing.

## 5. Measured performance

- [x] 5.1 GPT-6.2 Sol high owns Arcade memory probes, race response encoding and roster index paths. Work in order on F1 #1528, Telemetry #262, Telemetry #96. Reproduce each failure or cost before editing.
- [x] 5.2 GPT-6 Luna xhigh coordinates independent checks and integration. Compare cold and warm time, memory, full replay parity, response contracts, responsiveness and missing roster fallback. Record trade-offs and reject unproven changes.
- [x] 5.3 GPT-6.3 Astra high independently reviews the exact diff, executed evidence and remaining risks. Require APPROVED. On REJECTED, return fixes to Sol, rerun verification and repeat independent review before continuing.

## 6. Promotion review

- [x] 6.1 GPT-6.2 Sol high checks quiet laps, supplied events and incomplete cache evidence. The coordinator isolates the viewer environment in the parent launcher.
- [x] 6.2 Verify the offline replay, real subprocess startup and CLI status with no credentials or provider requests.
- [x] 6.3 Require independent GPT-6.3 Astra high approval of each correction and repeat failed checks before promotion.
