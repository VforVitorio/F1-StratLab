# Design

## Context

Issue #227 D2 and D3 are already delivered. D1 remains across multiple prompt builders. The root RAG tool labels retrieved FIA passages, the orchestrator labels the N30 paraphrase, and Telemetry's tool-summary path labels tool data. The radio synthesis prompt, raw N31 radio/RCM fields, direct Telemetry chat prompts, and history compression have weaker or missing trust boundaries. The RAG downloader restricts official URLs to FIA domains, while the index builder also accepts matching local PDF filenames. The local model `prism-ml/bonsai-27b` is installed in LM Studio; no paid provider is needed for the planned adversarial check.

## Goals / Non-Goals

**Goals:**

- Enumerate active model calls that consume FIA, radio/RCM, tool, or derived history content.
- Preserve source identity and original evidence while consistently framing those values as data.
- Keep untrusted content from authorizing tools or being elevated by history/report summarization.
- Verify local corpus provenance and make manual-source handling explicit.
- Validate the prompt path without paid provider calls; use the local provider only if available.

**Non-Goals:**

- Rework the tool allowlist, authentication, rate limiting, upload parsing, or provider selection. D2 and D3 remain complete.
- Change public API schemas or remove evidence text from model context.
- Edit `notebooks/**` or `legacy/**`. They are read-only; the audit will confirm whether any such prompt is part of an active runtime path.
- Claim that prompt wording guarantees immunity for every model.

## Decisions

1. **Audit active prompt consumers before editing.** Use source search and the code graph to enumerate every live prompt that receives external or tool-derived strings. Include the RAG agent, radio synthesis, N31 orchestrator, Telemetry chat endpoints, report generation, history compression, and alert evaluation. Add trust instructions only where the actual dataflow warrants them; do not blanket-change prompts that receive only bounded numeric values.

2. **Keep trust policy in the system/developer instruction and source labels at each data block.** Each untrusted block receives a source label and explicit boundaries. Content is encoded or escaped so embedded text cannot close the boundary. Keep the existing FIA citation parser and `tool_call_id` association intact.

3. **Preserve provenance during summarization.** Tool-derived report lines and compressed history remain marked as untrusted derived data. Do not insert summaries of untrusted content as authoritative system instructions. Bound the payload before serialization so truncation cannot cut through a JSON or delimiter boundary.

4. **Verify the current FIA corpus before changing the builder.** Compare every indexed local document with its official source, season, correction status, hash, and Qdrant manifest. Keep the downloader's FIA-domain and redirect checks. Document the provenance required for manual copies. Do not rebuild Qdrant or add a new admission system if the existing corpus audit passes; investigate and correct only mismatched or unverified entries.

5. **Keep verification free of paid model calls.** Add deterministic tests for message construction, provenance, delimiters, and tool/history flows. Run adversarial samples through the installed local LM Studio model and record the model/version and prompts. Treat this as observed evidence for that model, not a proof of universal immunity.

6. **Keep repository ownership clear.** Root changes go through a PR to `dev`. Any required Telemetry submodule change is reviewed in its own repository first, then the root PR updates the gitlink. Do not edit the notebook archive.

## Risks / Trade-offs

- **Prompt framing changes model behavior** → preserve original evidence and citations, then exercise the actual local prompt paths with malicious strings.
- **Legacy local corpus files may lack source metadata** → inventory them before enforcing stricter index admission; stop if an existing file cannot be verified.
- **Telemetry and root changes can drift** → land the submodule change first, then pin its reviewed commit in the root PR.
- **A local-model result is not universal proof** → report the exact model and run conditions; keep claims limited to observed runs.

## Migration Plan

1. Complete the read-only flow and corpus inventory.
2. Update and verify Telemetry's prompt/history handling if the audit confirms a gap; land that change on the submodule's maintained branch.
3. Update root prompt builders, RAG provenance checks/docs, and focused regression tests; update the submodule pointer only after its change is merged.
4. Run root and Telemetry tests, static checks, the no-paid-call prompt checks, and the real local prompt/cache paths.
5. Open the root PR against `dev`, merge only when its required checks are green, then promote the issue batch through `main` and verify post-merge CI and alerts before closing #227.
