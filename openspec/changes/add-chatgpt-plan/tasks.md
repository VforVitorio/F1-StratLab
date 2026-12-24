## Read first on every resume

Start with the handoff in tasks.md, then read design.md and the delta spec. Check the first unchecked task, current branch and local execution record before writing code. Apply the delegation checkpoint in every phase. This change tracks #1518.

## Delegation rule

GPT-6.3 Astra medium leads cross-surface integration and owns the visible UI. Independent GPT-6.3 Astra high reviewers alone approve phase gates. Before substantial work, announce and assign the named work to GPT-6.2 Sol high with bounded context, disjoint files, relevant skills and acceptance evidence. Use GPT-6.3 Astra high for independent review. Never silently replace a required worker or reviewer with coordinator work. If unavailable, report the gap. Reuse an active worker only after checking its status. Never send live credentials to workers.

## Phase gate

Every phase ends with a read-only Astra high review of actual changes and executed evidence. Astra must explicitly say APPROVED or REJECTED, with file and line evidence, failures attempted and unresolved risks. Advance only after APPROVED. On REJECTED, assign each finding to Sol, integrate the correction, rerun affected checks and request a fresh Astra review. Repeat until Astra approves or a real blocker is reported. The coordinator cannot self-approve or waive a finding. Do not send live credentials to Astra. OpenSpec cannot launch workers, so the coordinator must launch them and record their IDs and outcomes in the local execution log.

Run `openspec instructions apply --change add-chatgpt-plan --json`, read all context files, inspect both git statuses and the first unchecked task. Check `.git/chatgpt-plan-progress.md` before resuming. Record delegation, phase evidence, review decision, fixes and next action there without secrets. Do not put personal identifiers, agent attribution or private execution logs in Git history.
## 0. Baseline and coordination

- [x] 0.1 Delegate. No implementation delegation remains. Prior Sol high audits covered strategy, Telemetry and official contracts.
- [x] 0.2 Integrate. Reconcile findings, branch isolation, locks and existing work.
- [x] 0.3 Verify. Offline request/tool/stream checks and strict OpenSpec validation.
- [x] 0.4 Astra gate. GPT-6.3 Astra high, exact model verified in session metadata, approved after two initial rejections were corrected. Request read-only GPT-6.3 Astra high approval on the baseline and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.

- [x] 0.5 Correction loop. If Astra rejects, delegate fixes or missing verification to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat until explicit approval. If blocked, record blocker and stop without advancing.

## 1. Account feasibility gate

- [x] 1.1 Delegate. Sol high workers independently reviewed OAuth lifecycle and Responses probing. Integrated the narrow connections/connect/auth_for/sign_out boundary in design.md. Neither worker used credentials or inference.
- [x] 1.2 Integrate. Sol high delivered OAuth/credentials in chatgpt_auth.py, chatgpt_credentials.py and test_chatgpt_auth.py. A second Sol high delivered the guarded Responses helper and tests. Luna declared PyJWT[crypto] and filelock, integrated PlanAuth.client() with Responses, and verified the files and contract.
- [x] 1.3 Verify. In both suites, 103 tests pass offline. Ruff, mypy, uv lock check and strict OpenSpec validation pass. Loopback OAuth and MockTransport Responses used fake credentials. No real API call or external network was made. Guarded PlanAuth blocks redirects, methods and origins.
- [x] 1.4 Pre-login Astra gate. GPT-6.3 Astra high, exact session model verified, APPROVED for user sign-in. GPT-6.3 Astra high reviews the offline auth and probe code, tests and scope. Require explicit approval before opening the user browser or accepting real credentials.
- [x] 1.5a In-app review. Use Telemetry Chat as the account setup entry point. Show the selected local account and grant, distinguish setup from pending Chat, Arcade simulation and CLI provider activation, support decline and request explicit consent with the saved client. Verify the visible host preview in Computer Use and inspect Playwright screenshots, network and console offline.
- [x] 1.5b Independent pre-login gate. Require a fresh read-only GPT-6.3 Astra high APPROVED verdict on the integrated UI, host, authentication changes and offline evidence. Repeat the correction loop on rejection. Phase 1.4 approval does not cover this change.
The user deferred all live account checks to phase 7. Gate 1.5b closes only the offline account phase. Do not start OAuth during phases 2 through 6.
- [x] 1.7 Correction loop. Five phase-1.4 Astra review attempts included automatic-review block and successive findings. Sol corrections were integrated and offline checks repeated. Final GPT-6.3 Astra high review APPROVED.

## 2. Provider boundary

- [x] 2.1 Delegate. Delegate provider resolver and session propagation to Sol high; delegate stream transport and failure tests to a second Sol high on disjoint files.
- [x] 2.2 Integrate. Resolve the same per-user machine connection for Arcade, CLI and Chat. Require explicit provider selection for each surface. Handle namespaced tools, completion, quota, cancellation, renewal and disabled inference. Preserve API and LM Studio.
- [x] 2.3 Verify. With inert API key and network denied, prove zero paid routes including warmup and retry. Inspect payloads and tool IDs.
- [x] 2.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 2.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 3. Fast strategy

- [x] 3.1 Delegate. Delegate N31 and warmup to Sol high; assign separate Sol high offline replay regression tests.
- [x] 3.2 Integrate. Adapt fast path, deterministic quiet laps and recommendation schema. Verify the maintained CLI launcher and Arcade simulation use the selected connection through the viewer, worker and PITWALL. Keep both marked pending until verified.
- [x] 3.3 Verify. Offline 2025 replay preserves routing, timing, Monte Carlo draw count and one valid decision per eligible lap.
- [x] 3.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 3.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 4. Rich strategy and tools

- [x] 4.1 Delegate. Delegate specialist adapters to Sol high and ReAct/RAG tools to a separate Sol high, with file ownership.
- [x] 4.2 Integrate. Cover N26-N30, FIA evidence, tool validation and call order. Preserve N25 predictions and defaults.
- [x] 4.3 Verify. Offline rich replay, missing signals and no-LLM. Test bounded concurrency offline. Defer account-specific limits to phase 7.
- [x] 4.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 4.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 5. Telemetry Manager

- [x] 5.1 Delegate. Delegate backend and isolated transport work to Sol high. Astra medium owns the visible UI and Computer Use verification.
- [x] 5.2 Integrate. Activate Chat with the same machine connection as Arcade and CLI. Implement account/model choice, chat, history, tools, reports, Stop and session isolation. Keep credentials on the host. Replace the pending labels with verified surface status after acceptance.
- [x] 5.3 Verify. Fixtures, SSE, report contracts, browser errors and screenshots. Confirm tabs do not trigger inference.
- [x] 5.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 5.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 6. Independent adversarial review

- [x] 6.1 Delegate. Assign separate read-only Astra high security and behavioral audits. Sol owns all fixes.
- [x] 6.2 Integrate. Review revocation, expired tokens, stale accounts, concurrent refresh, quota failures, partial streams, unintended billing and preserved strategy.
- [x] 6.3 Verify. Reproduce findings, validate Sol fixes and rerun affected tests. No unresolved high-severity issue.
- [x] 6.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 6.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 7. Live acceptance

- [x] 7.0a Visual confirmation. Show the explanatory dialog in the actual app and obtain explicit confirmation before enabling login. Announce when the user must sign in personally. Never automate approval.
- [x] 7.0b Live account check. After both gates, have the user click Continue personally and verify consent and then the account catalog. Require a separate explicit request for one minimal response, schema and one inert local tool using included plan allowance only. Stop if billing is ambiguous.
- [x] 7.0c Astra gate. GPT-6.3 Astra high reviews the completed live gate and evidence. Require explicit APPROVED or REJECTED, with file and line evidence, failures attempted and unresolved risks.

- [x] 7.1 Delegate. Sol high owns replay checks; separate Sol high owns chat and visual checklist. Coordinator alone handles live account.
- [x] 7.2 Integrate. Use the minimum included allowance only, GPT-6 Luna low on every role, no API key or purchased credits. Verify longer runs and concurrency offline. Stop on billing ambiguity.
- [x] 7.3 Verify. Compare replay, Arcade, PITWALL and Telemetry. Record actual account outcomes without secrets. Offline evidence does not substitute for unavailable live evidence.
- [x] 7.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 7.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

## 8. Installation and handoff

- [x] 8.1 Delegate. Assign clean install in the current checkout to Sol; assign packaging/docs review to another Sol.
- [x] 8.2 Integrate. Verify wheel, Telemetry install, Docker, regressions and OpenSpec. Remove only installations created by this change.
- [x] 8.3 Verify. Report branch diffs and verification. Verify the Telemetry candidate and proposed submodule pointer without merging. No release.
- [x] 8.4 Astra gate. Request read-only GPT-6.3 Astra high approval on the integrated diff and executed evidence. Require explicit APPROVED or REJECTED with file/line evidence, attempted failures and unresolved risks. No credentials. No self-approval.
- [x] 8.5 Correction loop. If Astra rejects, delegate fixes to GPT-6.2 Sol high, integrate and retest, then request Astra high review again. Repeat this pair until explicit approval. If blocked, record blocker and stop without advancing.

- [ ] 8.6 Final acceptance before merging. Give the user verified PowerShell commands for Arcade and the account selector. The user must personally select their ChatGPT allowance, choose Qatar (Lusail 2025) and run a few laps. Guide them through the lap evidence, provider, reasoning, one decision per eligible lap and absence of paid fallback. Wait for explicit user acceptance on the final candidate. No merge to dev or main in either repository before this check. Repeat on material changes.
- [ ] 8.7 Only after 8.6 and applicable publication authorization, verify Telemetry CI and its parent pointer, promote through dev and main, and verify CI on both heads. No release.
