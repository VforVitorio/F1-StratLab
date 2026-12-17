# Tasks

## 1. Root test gates

- [x] 1.1 Replace the 40-node CI floor with 90% minimums for collected and non-skipped cases. Verify the values against the 1,876 collected and 1,528 executed test nodes from the recorded Linux CI baseline, including legitimate skips.
- [x] 1.2 Mark the fresh-process agent import probes as data-tier, skip only when the known routing metadata is absent, and fail on non-zero exit or malformed output when model artifacts are available. Verify the subprocess imports the real orchestrator locally and from the manual nightly data-tier run without model API calls.
- [x] 1.3 Make dependency smoke tests fail for missing required packages and skip tiktoken only for recognized network errors. Verify an absent required import and a non-network error fail.
- [x] 1.4 Replace Arcade streaming test sleeps and ineffective assertions with observable sender/socket events. Verify stalled writes, factory recovery, latest-snapshot delivery, and thread cleanup through the real socket server.
- [x] 1.5 Update the testing guide to describe the collection and execution gates and their measured baseline.

## 2. Telemetry test contracts

- [x] 2.1 Split source-only GP scoping checks from data-backed integration tests and verify every frame-passing call is scoped, including two calls in one function and the direct tire-range setup. Reject empty literal state as proof of scoping. Verify the static guard runs in the lightweight CI job and synthetic two-race cases exercise the real scoping helper.
- [x] 2.2 Enforce finite Telemetry LLM timeouts from above zero through 86,400 seconds at configuration load. Verify distinct overrides reach normal and streaming requests for both providers, and reject NaN, infinity, zero, negative, and oversized values without making provider requests.
- [x] 2.3 Strengthen mandatory-stop, pit-lane, and cached-frame tests with known expected values. Verify both true and false pit-lane states, the unknown case, and that endpoint calls do not mutate the shared frame.
- [x] 2.4 Update the pinned parent-source SHA to the current parent main commit and run the API-boundary job with zero skips.

## 3. Workflow scope

- [x] 3.1 Add the docs prerender script to CodeQL's JavaScript path filter and add the pull-request read permission. Verify the YAML filter selects the script and JavaScript analysis remains enabled.
- [x] 3.2 Narrow mypy's path filter to all local Python sources and stubs under `src/` and `scripts/`, plus dependency and workflow configuration. Verify it still runs for imported Python files outside `src/rag/` and skips documentation-only and UI-only changes.
- [x] 3.3 Keep Telemetry Python jobs enabled for webapp-only changes until a dedicated CI run measures the saving and confirms shared-file coverage.

## 4. Integration verification

- [x] 4.1 Run the targeted root and Telemetry tests without model API calls, including the fresh subprocess import, real Arcade socket tests, synthetic scoping checks, and Telemetry timeout validation.
- [x] 4.2 Run the root fast suite and Telemetry CI test tier. Confirm expected data-backed skips are explicit and the collected and executed test floors pass.
- [x] 4.3 Review the final diff with Astra and validate the OpenSpec change. GitHub Actions remain pending until the branch is pushed.
