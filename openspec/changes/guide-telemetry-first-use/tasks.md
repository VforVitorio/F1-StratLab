# Tasks

## Read-first handoff

Wait for explicit user approval of this plan before implementation. At start or resume, reread #41, #137, this change, routing and the current phase. Check active workers and both working trees. Paths below start at `src/telemetry/webapp/src`. Announce authorized workers and verify model IDs, effort and Standard speed before accepting work. Stop if Fast cannot be excluded, including retries and nested work. No paid calls.

Every phase requires an independent GPT-6.3 Astra medium verdict. Approval of this plan selects medium for the routine adversarial reviews of #41 in place of the parent high default. Escalate to a separate GPT-6.3 Astra high review only for a material unresolved risk under the routing policy. Reviewers inspect the integrated revision and executed evidence, cite file and line, attempted failures and residual risks. They never implement. Log assignments, IDs, timings, evidence and verdicts privately. The coordinator cannot self-approve. Terra reviews rendered evidence where useful and cannot replace Astra.

## 1. Real session setup

- [x] 1.1 GPT-6.2 Sol high owns `features/home/HomePage.tsx`, `components/SessionLauncher.tsx` under Home, setup preferences and adjacent tests. Add the Home setup action and staged toolbar. Test cascade resets, cancellation, Apply, stale storage, conflicting deep links and the 2025 Strategy guard. Document the saved fields in setup copy.
- [x] 1.2 Luna xhigh integrates and verifies fresh and returning profiles in a production build. Capture matched before/after Home transfers, time to usable setup, Apply to first chart and cold/warm request counts through Compare. Exercise failed index, storage and prewarm. Ask GPT-6.1 Terra medium to check layout and disabled-state explanations.
- [x] 1.3 Independent GPT-6.3 Astra medium challenges persistence and duplicate work. On REJECTED, GPT-6.2 Sol high corrects, Luna reintegrates and reruns 1.2, then Astra reviews again until APPROVED or blocked.

## 2. Isolated tutorial and entry points

- [x] 2.1 GPT-6.2 Sol high owns `features/onboarding/`, local fixtures, minimal presentation extracts from the six design targets and isolation tests. Prove all six render offline with no live hooks, store writes, provider actions or API requests. Include accurate guidance for both Chat host states.
- [x] 2.2 GPT-6.2 Sol medium owns `app/Shell.tsx`, `app/Rail.tsx`, `features/home/HomePage.tsx` and entry tests. Wire inline Start and Skip, optional setup, lazy Help dialog, focus and exit controls. Test acknowledgement, repeated launch and unavailable index.
- [x] 2.3 Luna xhigh integrates and walks all six stops in a browser. Compare idle and tutorial network traces, console and storage. Check full URLs, scroll, focus, real unsent draft and existing conversation across Escape, Skip and Finish. Ask GPT-6.1 Terra medium to compare preview labels with live controls.
- [x] 2.4 Independent GPT-6.3 Astra medium challenges isolation and draft retention. On REJECTED, the owning GPT-6.2 Sol medium or high corrects, Luna reintegrates and repeats 2.3, then Astra reviews again until APPROVED or blocked.

## 3. Responsive spotlight

- [x] 3.1 GPT-6.2 Sol high owns spotlight layout, anchors and tests in `features/onboarding/`. Assert current-target bounds and zero card overlap in both directions, including delayed layout, nested scroll, resize, duplicate and absent targets. Test keyboard operation and reduced motion.
- [x] 3.2 Luna xhigh integrates and runs npm run lint, npm run typecheck, npm test and npm run build from webapp. Replay both entry paths in the production browser at desktop and mobile widths. Record each step's rectangles, screenshots, focus order, console, request deltas and final timings against phase 1. GPT-6.1 Terra medium reviews clipping, target accuracy and readability.
- [x] 3.3 Independent GPT-6.3 Astra medium challenges stale rings, inaccessible controls and regressions across all phases. On REJECTED, GPT-6.2 Sol high corrects, Luna reintegrates and repeats affected checks and 3.2, then Astra reviews again until APPROVED or blocked.
