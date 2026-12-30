# Tasks

## Read-first handoff

The user authorized implementation immediately after planning. Only the parent coordinator dispatches workers. On start or resume, reread this change, #1407 and current routing, check active assignments and both working trees. Preserve concurrent edits. Announce workers and verify Standard speed before launch, including retries. No nested agents, Fast, paid calls, branch changes, commits or pushes. Keep work inside the checkout.

Luna xhigh coordinates. All Sol roles use GPT-6.2 Sol high. Terra Visual uses GPT-6.1 Terra medium. Astra Review uses independent GPT-6.3 Astra medium per explicit user direction overriding the default high effort. Verify identities and record worker IDs, commands, results and verdicts privately. Reviewers never implement. Paths below are relative to Telemetry.

## 1. Capture and verify the catalog

- [x] 1.1 Sol Runner owns webapp/package.json, both lockfiles, Playwright config and webapp/visual/shared/. Prove the pinned container smoke test, publish the fixture interface and enforce manifest completeness. Demonstrate rejection of missing snapshots and unexpected requests.
- [x] 1.2 Sol Timing owns webapp/visual/{dashboard,comparison,theme}/. Provide seven recipes, local inputs and candidate images with selected-lap, replay-position and theme evidence.
- [x] 1.3 Sol Race owns webapp/visual/race/. Provide ten recipes, fixtures and candidates with distinct chart and panel assertions.
- [x] 1.4 Sol Models owns webapp/visual/{lab,strategy}/. Provide fifteen recipes, fixtures and candidates with all six model outputs and four agent tabs visible in their respective states.
- [x] 1.5 Sol Chat owns webapp/visual/chat/. Provide five recipes, local stream and report fixtures and candidates. Demonstrate zero provider calls.
- [x] 1.6 Luna integrates all surfaces and runs the full catalog. Terra Visual inspects all 37 images and six landing comparisons, checking clipping, wrong states, console errors and parity gaps. Luna records findings, runs two clean comparisons, demonstrates a failing banner mutation with diff and verifies the restored run.
- [x] 1.7 Astra Review independently runs the checks and challenges coverage, rendering and sensitivity. Require APPROVED or REJECTED with file and line evidence, attempted failures and residual risks. On rejection the owning Sol corrects, Luna reintegrates and retests, Terra rechecks affected images and Astra repeats until explicit APPROVED or a reported blocker. No self-approval.

## 2. Enable webapp CI

- [x] 2.1 After phase 1 approval, Sol CI owns .github/workflows/webapp-ci.yml and webapp/visual/README.md. Reuse the webapp filter, frozen build and verified image. Compare read-only, retain expected/actual/diff artifacts and document explicit candidate regeneration and review.
- [x] 2.2 Luna integrates and exercises the CI command locally against reviewed files. Check clean and defective runs, unchanged baseline hashes, existing webapp checks and skip behavior. Terra Visual verifies the exported diff is legible and identifies the failing state.
- [x] 2.3 Astra Review independently inspects workflow permissions, update isolation and executed evidence. Require file and line findings, attempted failures, risks and explicit APPROVED or REJECTED. On rejection Sol CI or the owning Sol corrects, Luna reintegrates and reruns, Terra rechecks visual changes and Astra repeats until APPROVED or a reported blocker. No self-approval.
- [ ] 2.4 Luna hands off reviewed files to the owner for versioning. Once available, verify the committed set and actual Telemetry webapp CI result. Keep remote verification pending until evidence exists.
