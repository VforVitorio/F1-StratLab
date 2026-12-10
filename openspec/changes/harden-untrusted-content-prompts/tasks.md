# Tasks

## 1. Confirm the live D1 boundary

- [x] 1.1 Inventory every active LLM prompt that receives FIA, radio/RCM, tool, or derived-history content across the root package and Telemetry; verify the inventory against source search, call/import relationships, and each actual prompt constructor. Confirm notebook copies are not runtime imports and leave notebooks unchanged.
- [x] 1.2 Verify the four local FIA PDFs against the official source URLs, season/correction records, local hashes, and the Qdrant manifest; inspect the five residual chunk differences reported by the read-only audit. Record the evidence in the RAG trust documentation and verify no unapproved source is represented as official. Evidence is in `verification.md`.
- [x] 1.3 Refuse incremental indexing when a pinned source edition changes or disappears, so obsolete chunks cannot remain beside the replacement. Require a full rebuild and verify rejection happens before Qdrant mutation.

## 2. Harden root prompt paths

- [x] 2.1 Add explicit untrusted-data policy and safe boundaries to the N30 RAG system prompt and retrieval output; verify a hostile passage is preserved byte-for-byte as evidence, cannot terminate its data block, and remains correlated to the actual tool call in RAG tests.
- [x] 2.2 Delimit radio/RCM inputs to N29 and radio/regulation outputs to N31, including both standard and rich engine paths; verify prompt-construction tests preserve numeric fields, citations, and source text while marking instructions inside evidence as inert.
- [x] 2.3 Audit N26/N27/N28 ReAct prompts and the alert evaluator for tool outputs containing free text; update only consumers that receive untrusted content, and verify each changed path with a malicious-string prompt test.

## 3. Preserve trust in Telemetry chat

- [x] 3.1 Apply the untrusted-content policy to direct `/message` and `/stream` prompts as well as the existing tool-summary prompt; verify API message-construction tests cover all three entry points.
- [x] 3.2 Preserve tool-result provenance in report history and history compression; do not promote derived untrusted summaries to system instructions, and ensure truncation leaves a valid structured payload. Verify report, serialization, and over-limit history tests.
- [x] 3.3 Run the Telemetry chatbot test suite against the actual submodule checkout and prepare its own reviewed PR if code changes are required; verify the root submodule pointer refers to that merged commit. PR #245 is merged at `c0e9bea` and the root submodule worktree now points there.

## 4. Verify the adversarial path

- [x] 4.1 Run the deterministic hostile-content cases through the real prompt builders and tool-routing path; verify the source text remains available as data and cannot authorize another tool call.
- [x] 4.2 Run the same cases through the locally installed LM Studio model without a paid provider; record the model, prompts, outputs, and repetitions. If it follows injected instructions, keep the issue open and revise the boundary before proceeding. Results and inconclusive paths are documented in `verification.md`.

## 5. Integrate and close

- [ ] 5.1 Run root tests on Python 3.11 and 3.12, the Telemetry suite, lint, typecheck, and dependency/security checks; verify the installed runtime path uses the updated prompt and provenance code.
- [ ] 5.2 Merge the Telemetry change first if needed, then open the root PR to `dev`; promote the reviewed result to `main` only after required checks are green. Verify post-merge CI, OSV/Dependabot status, and the main-branch prompt paths before closing #227.
- [ ] 5.3 Update the project snapshot with the verified main commit, issue outcome, remaining #228 security work, and the milestone status; verify the memory note reflects live GitHub state.
