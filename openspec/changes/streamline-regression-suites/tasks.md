# Test maintenance handoff

Use the reviewed replay and telemetry changes as the baseline. Keep experiments isolated and run without external model calls. Compare the same selections before and after each batch.

## 1. Inventory and verify the proposed cuts

- [x] 1.1 GPT-6.2 Sol high inventories parent Python, Telemetry Python and browser suites separately and measures the main costs.
- [x] 1.2 The coordinator verifies the baseline counts and records representative fault injections.
- [x] 1.3 GPT-6.3 Astra high challenges each proposed removal. Retain all cases with unique coverage and return rejected cuts to Sol for correction.

## 2. Consolidate measured duplication

- [x] 2.1 GPT-6.2 Sol high updates the parent and Telemetry Python tests, webapp tests and browser checks in separate scopes.
- [x] 2.2 GPT-6 Luna xhigh and the coordinator integrate the changes, compare selected tests, verify fault detection and measure elapsed time under matched conditions.
- [x] 2.3 GPT-6.3 Astra high independently reviews the actual diffs and verification evidence. Require APPROVED for every scope. On rejection, return changes to Sol and repeat integration, tests and review.
