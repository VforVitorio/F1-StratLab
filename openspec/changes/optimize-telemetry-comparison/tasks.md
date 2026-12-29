# Tasks

## Read first

Wait for approval. On every start or resume read the proposal, design, spec and current phase. Check active workers, both trees and main revisions. Use PIT. Luna xhigh coordinates. Announce workers and log actual IDs, assignments, evidence and verdicts privately. Paths are relative to src/telemetry. No paid calls.

Every phase requires authorized GPT-6.3 Astra high read-only review of changes and executed evidence. Verify model ID. Require APPROVED or REJECTED with line references, attempted failures and residual risks. On rejection the owning Sol corrects, the coordinator retests and Astra reviews again until APPROVED. Stop if delegation or review is unavailable. Never self-approve.

## 1. Establish the baseline

- [x] 1.1 GPT-6.2 Sol medium owns production build analysis of webapp/src/charts and webapp/src/features. Record manifest edges, Home and first-chart network bytes and all wrapper consumers.
- [x] 1.2 GPT-6.2 Sol high owns the read-only trace from ComparisonToolbar through backend/services/telemetry. Record indexed and fallback driver loads, cold and warm timings, requests and parses using the design matrix.
- [x] 1.3 Coordinator reproduces qualifying and race comparisons, saves payloads and screenshots and checks sample variability. Obtain GPT-6.3 Astra high APPROVED after the correction loop.

## 2. Evaluate session preparation

- [x] 2.1 GPT-6.2 Sol high owns webapp/src/features/comparison/ComparisonPage.tsx, queries.ts and focused tests. Try the existing helper only where phase 1 shows a cold gap. Test repeated edits, aborted selection, failed preparation, immediate Compare and deep links.
- [x] 2.2 Coordinator repeats the timing matrix, compares payloads and counts parses including Dashboard navigation. Keep or discard preparation with evidence. Obtain GPT-6.3 Astra high APPROVED after the correction loop.

## 3. Evaluate chart delivery

- [x] 3.1 GPT-6.2 Sol high owns webapp/src/charts and chart consumers under webapp/src/features. Test modular registration against the original build in isolation. Record compressed transfer, first chart timing and any surviving full imports.
- [x] 3.2 Coordinator verifies all consumers on desktop and mobile with local data, including themes, tooltips, zoom where present, exports, resize, playback, seek and finish. Check console and network. Keep or discard the change. Obtain GPT-6.3 Astra high APPROVED after the correction loop.

## 4. Verify the combined result

- [x] 4.1 GPT-6.2 Sol medium owns the evidence table for #137. Compare retained changes together against phase 1. Include raw runs, counts, medians, screenshots and separate decisions.
- [x] 4.2 Coordinator runs the production build, type checks, relevant web and backend tests and real browser comparisons. Verify data and replay parity. Obtain GPT-6.3 Astra high APPROVED after the correction loop before promotion.
- [x] 4.3 Promote the accepted chart changes through Telemetry dev and main and update the parent pin to the reviewed tree. [Telemetry #281](https://github.com/VforVitorio/F1_Telemetry_Manager/pull/281) published 9b5190b.

## Publication gate

Verify green main checks on both repositories and publish findings before closing [Telemetry #137](https://github.com/VforVitorio/F1_Telemetry_Manager/issues/137). Record the final parent commit and run links on the issue after the parent merge.
