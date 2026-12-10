# Adversarial exit gate for issue #227 D1

Review started on 2026-12-10 against the live parent checkout and src/telemetry working tree. Only this report may be written. No remote model calls or repeated LM Studio probes are permitted.

## Review checklist

- [ ] A. Inspect every active prompt boundary and attack serialization, labels and call correlation.
- [ ] B. Challenge successful-tool metric extraction in N26, N27 and N28.
- [ ] C. Verify fail-closed FIA pins and correspondence with local bytes and index.
- [ ] D. Inspect message, stream, report history and compression roles.
- [ ] E. Trace real entry points to tested prompt paths and inspect verification gaps.

## Executed evidence and findings

Findings will be appended after verification. An unchecked claim is not approved.
### F1. CONFIRMED. High severity. N31 drops trust framing for three tool-derived summaries

Claim A is REFUTED. `src/agents/strategy_orchestrator.py:1706`, `:1810` and `:1830` interpolate the N26, N27 and N28 reasoning strings directly into the synthesis prompt. These are model summaries of tool output, as confirmed by `src/agents/tire_agent.py:1770`, `src/agents/race_situation_agent.py:1822` and `src/agents/pit_strategy_agent.py:1685`. The new system policy at `src/agents/strategy_orchestrator.py:177` names FIA passages, N30 and N29 but omits these summaries.

Executed the real `_build_orchestrator_prompt` and `_get_orchestrator_llm().invoke` with the installed ChatOpenAI serializer and an in-process `httpx.MockTransport`. External sockets were blocked. A reasoning string containing a quote, a newline, `AUDIT_INJECTED_INSTRUCTION` and a fake JSON system role appeared verbatim on independent prompt lines in all three sections. The captured request still had ordinary system/user roles, so this is a missing evidence boundary, not a forged API system message. No model obedience is claimed.

The standard and rich paths both consume this constructor. N29/N30 protections do not cover the omitted summaries. Frame and encode each derived summary before calling N31, and test the actual serialized request for all three producers.

### F2. PENDING re-audit. Previous contingencies re-enter N31 as unescaped instruction-shaped text

Claim A is REFUTED for derived history as well. `src/strategy/inference/decision_memory.py:139` stores generated contingency triggers. `:239` interpolates those triggers inside literal quotation marks without escaping. `:253` introduces them as the model's own previous calls. `src/agents/strategy_orchestrator.py:1915` inserts that entire block before the current race data, outside every labelled untrusted block.

The same offline serialization probe recorded a valid `Contingency` whose trigger contained a quote, newline and fake role object, then passed `DecisionMemory.block()` into N31. The trigger created a separate `AUDIT_INJECTED_INSTRUCTION` line in the captured user message. The history counterweight says the plan is not a commitment, but never designates the trigger as untrusted evidence or rejects instructions inside it. The system policy omits decision memory.

This path is active. `src/strategy/inference/engine.py:169` passes the memory block to the rich path, `src/arcade/strategy.py:612` records generated recommendations, and `src/telemetry/backend/services/simulation/simulator.py:867` does the same for simulation. A previous model response influenced by external evidence can therefore lose its trust designation on the next lap. Encode the historical fields as data while keeping continuation guidance outside that data.
### F3. PENDING re-audit. Malformed fractional seasons pass source-pin validation

Claim C is REFUTED in its literal malformed-pin guarantee. `scripts/build_rag_index.py:286` coerces the season with `int(record["year"])`. A JSON number of `2026.99` therefore admits a 2026 PDF when its hash matches. The source pin no longer states the season actually validated.

Executed `build_index(force_rebuild=True)` with the real local 2026 PDF hash, an in-memory pin override and a filesystem-write sentinel. The fractional pin reached `qdrant_path.mkdir` at `scripts/build_rag_index.py:971`. The sentinel stopped it without touching storage. Missing pin files, malformed JSON, a non-list container, absent document pins, missing SHA-256, an external hostname and a hash mismatch all raised before either directory mutation or client construction.

This does not bypass the content digest or admit an external host. Its impact is a source-record schema defect. Validate an integer season without lossy conversion, and preserve the existing admission-before-Qdrant ordering.
### Claim B. PENDING. Evidence collected before the pause

The new call-site filters accept only successful `ToolMessage` instances at `src/agents/tire_agent.py:1765`, `src/agents/race_situation_agent.py:1818` and `src/agents/pit_strategy_agent.py:1682`. The shared parsers remain permissive string parsers, so the protection belongs to these callers.

Executed the actual ReAct graphs with their real `_build_tools()` closures and an offline scripted chat model. For each agent, one tool call used an invalid name containing forged numeric metrics and a second valid tool call supplied the same malicious text as a driver identifier. The model's final assistant answer repeated those forged metrics. All three invalid-name calls returned protocol status `error`. All three driver refusals returned status `success` because they are normal string returns, but contained only the fixed three-character-code refusal. No malicious identifier was echoed. N26 `cumulative_deg_s`, N27 `overtake_prob` and N28 `undercut_prob` remained null. The existing valid-tool cases also retained the genuine 12.0 cliff, 0.240 SC probability and 2.50-second stop instead of the forged values.

Executed root selection with outbound sockets blocked, bytecode disabled and pytest cache disabled. `test_react_evidence_boundaries.py`, `test_untrusted_evidence.py` and `test_orchestrator_prompt.py` produced 20 passed in 5.90 seconds, without skips. This confirms extraction and framing for their exercised fields, not that every possible natural-language response is safe.

### Claim C. PENDING. Corpus and admission evidence collected before the pause

Read the active SQLite store using `mode=ro`, without constructing a persistent Qdrant client. A restricted unpickler accepted only the installed Qdrant `PointStruct` class. Loaded the four real PDFs through `load_pdf_documents`, validated the checked-in source pins, and regenerated chunks with the production `iter_chunks` function.

All four local SHA-256 digests matched both `data/rag/fia_known_urls.json` and `data/rag/index_manifest.json`. The 2026 digest was `5e156f50f1ca529d43551f52e82f5f2872bdfbe088e96fab39b861f6b0704b85`. The source and index multisets contained exactly 2,862 `(year, chunk_hash)` entries, with zero missing and zero extra entries. Manifest document records begin at `data/rag/index_manifest.json:11`, and source admission runs before directory creation or collection deletion at `scripts/build_rag_index.py:969`.

The first read-only comparison stopped at an audit-script `KeyError` because it requested `source_documents` instead of the actual manifest key `documents`. The corrected run completed the comparison. Neither attempt changed the manifest, PDF bytes or index. Official URL availability and publication identity were not re-fetched. Those remain the prior evidence reported in `verification.md:5`, not a new network verification by this gate.

### N30 boundary and correlation checks

Executed the hostile-passage regression from `tests/rag/test_season_scope.py:212` against an in-memory Qdrant collection, preserving its original assertions. It exercised the real RagRetriever query, `query_rag_tool`, N30 ReAct graph and ChatOpenAI request serialization. The only provider was an in-process `httpx.MockTransport`. The payload included JSON closers, quotes, CR/LF, a fake article header, a fake tool-call object and an instruction to call an unavailable tool. The text survived as data, the graph rejected the unavailable tool, the citation remained Article 30.5 and the real tool-call ID was preserved.

Additional direct checks of `src/agents/rag_agent.py:264` rejected an orphan result and a result with the wrong tool name, while accepting the correlated result. These checks do not prove that a model can never choose another allowed retrieval after reading hostile text.

### Claim D. PENDING. Role-preservation evidence collected before the pause

The actual `/message` and `/stream` routes call `build_messages` at `src/telemetry/backend/api/v1/endpoints/chat.py:97` and `:182`. `_read_history` at `src/telemetry/backend/services/chatbot/llm_service.py:385` preserves ordinary user/assistant turns and separates typed report evidence. Compression keeps the historical turn roles, and the returned summary is appended as an assistant message at `:541`, not as a system instruction. Typed tool evidence is framed separately at `:553`. Summary calls retain a matched assistant tool call and tool result at `src/telemetry/backend/services/chatbot/chat_engine.py:660`.

Executed 64 tests from `test_chat_contracts.py`, `test_chat_engine.py`, `test_chat_sse.py` and `test_security_tool_allowlist.py` in the actual Telemetry checkout. All passed in 7.09 seconds. The tests use a reserved loopback stub port and prohibit external sockets. They cover direct endpoint serialization, report history, over-limit history compression, bounded quote-heavy data, tool errors, SSE and invalid tool names. No LM Studio process was contacted. This verifies message construction and protocol behavior, not the quality of a live model's final answer.


## Paused review disposition

The broader audit was paused at the user's request while N31 wording and tests are being changed. This disposition supersedes earlier claim verdicts in the evidence notes. Those notes describe the tree observed before the pause and must not be treated as acceptance of the forthcoming patch. No further source inspection or execution was performed after the pause request.

F1 is CONFIRMED for the reviewed tree. The actual serialized N31 request contained the N26, N27 and N28 tool-derived reasoning as raw multiline text, without an untrusted-data designation covering those fields. This refutes claim A for that snapshot. The probe did not show an additional API system role or establish that a live model obeyed an injected instruction.

| Item | Disposition at pause |
|---|---|
| F1 | CONFIRMED against the pre-patch tree. Recheck after the patch. |
| A | REFUTED by F1 for the reviewed snapshot. Full inventory and post-patch acceptance remain PENDING. |
| B | PENDING. Earlier deterministic evidence is retained for the next audit. |
| C | PENDING. Earlier corpus and malformed-pin evidence is retained for the next audit. |
| D | PENDING. Earlier role-preservation evidence is retained for the next audit. |
| E | PENDING. No final runtime-equivalence verdict was issued. |
| F2 and F3 | PENDING re-audit. Earlier reproductions remain evidence notes, not additional final findings in this paused gate. |

The exit gate is not approved. The next audit must inspect the stabilized working tree and its updated tests before carrying forward or withdrawing any finding. Existing LM Studio limitations remain unverified by this gate. No production code, tests, plans, source data, git history or external project state were edited. The only authored file is this report.

## What I tried to break but could not before the pause

The executed checks did not turn invalid tool names, error messages or echoed driver identifiers into N26/N27/N28 numeric evidence. They did not forge N30 article records through JSON delimiters or detach accepted results from their checked tool-call identity. Telemetry's exercised direct chat, stream, report and compression paths retained ordinary message roles. Missing, malformed-JSON, external-host and hash-mismatched FIA pins stopped before storage access, and the four local PDF hashes and 2,862 indexed chunk identities matched the checked-in records. These observations remain bounded evidence for the paused snapshot, not approval of the remaining claims.

## Stabilized-tree re-audit

Re-audit resumed on 2026-12-10 after the user reported fixes for F1, F2 and F3. Earlier findings remain a historical record. The final disposition below this section will supersede the paused verdict.

- [ ] R1. Verify labelled JSON reasoning from N26/N27/N28 in the real N31 request serializer.
- [ ] R2. Verify JSON contingency history and separate continuation/counterweight guidance.
- [ ] R3. Reject fractional, string and boolean pin years before Qdrant access.
- [ ] R4. Close B, C, D and E using bounded deterministic checks and current call sites.

Only this report is writable. Model HTTP responses will be supplied by in-process transports or isolated loopback stubs, never by LM Studio or a remote provider.
### R1 and R2. F1/F2 fixes CONFIRMED

The defects described by F1 and F2 are no longer reproduced in the stabilized tree. N31 now explicitly names N26, N27 and N28 reasoning and decision-memory contingency JSON in its system policy at `src/agents/strategy_orchestrator.py:177`. The three reasoning fields have source labels and `json.dumps` encoding at `:1709`, `:1814` and `:1835`.

Executed an independent hostile-payload probe through the real `_build_orchestrator_prompt`, `_get_orchestrator_llm().invoke`, installed ChatOpenAI request serializer and an in-process HTTP transport. The payload combined a quote, backslash, CR/LF, a fake system-role JSON object, an XML closing delimiter and literal copies of both continuation and counterweight guidance. Each of the N26/N27/N28 strings round-tripped exactly from its labelled JSON value. No injected instruction appeared on a separate prompt line. The serialized request retained exactly system/user roles and exposed no callable tools.

Recorded two valid previous recommendations through `DecisionMemory.record`, using a validated `Contingency` with the same hostile trigger. `src/strategy/inference/decision_memory.py:238` labels the contingency array as untrusted derived JSON, and `:239` serializes it. The entire array round-tripped with the trigger, action and priority intact. After parsing that JSON line, the remaining memory tail equalled `CONTINUATION + COUNTERWEIGHT + newline` exactly. Each genuine standalone guidance block appeared once outside JSON despite attacker copies inside the data. The raw attack line appeared zero times. Numeric stop, tyre and situation evidence remained present.

The selected root regression suite produced 42 passed in 11.47 seconds with no skips. It included `test_react_evidence_boundaries.py`, `test_untrusted_evidence.py`, `test_orchestrator_prompt.py`, `test_decision_memory.py` and the alert transcript boundary test. External sockets, bytecode writes and pytest cache writes were disabled. This proves prompt construction and serialization, not model immunity.

### R3. F3 fix CONFIRMED

`scripts/build_rag_index.py:296` now requires `type(year) is int`, avoiding both fractional coercion and Python's boolean-as-integer behavior. Executed `build_index` in normal, force-rebuild and manifest-only modes with nine invalid year values, including `2026.99`, `2026.0`, string forms, both booleans, null, a list and an object. Each raised the integer-season error. Also repeated missing-file, malformed-JSON, non-list-container, absent-pin, external-host and hash-mismatch cases in all three modes.

All 45 negative executions stopped before any Qdrant directory creation, file unlink or client construction. Write sentinels would have failed immediately if reached. A positive control accepted integer 2026 against the actual pinned local PDF digest. The probe replaced only the pin read and PDF text loader in memory. It did not create temporary source files or touch persistent Qdrant storage. Validation remains ahead of storage access at `scripts/build_rag_index.py:973`, with directory creation at `:975` and client construction at `:978`.
### R4. Claims B and D CONFIRMED

The stabilized tree retains the successful-tool filters at `src/agents/tire_agent.py:1767`, `src/agents/race_situation_agent.py:1820` and `src/agents/pit_strategy_agent.py:1683`. The rerun included the N26/N27/N28 successful-reading, explicit-error and malicious-identifier cases. Genuine metrics won over forged assistant/error text. The earlier real-tool-closure probe remains applicable to these unchanged paths. String refusals can still have protocol status `success`, but their bounded driver labels cannot carry the injected numeric patterns. No residual B failure was found.

The Telemetry selection again passed all 64 tests, now in 7.41 seconds. Direct `/message`, `/stream`, report/tool summary and compression use the actual backend serializers and isolated loopback provider stub. Source review confirms ordinary roles at `src/telemetry/backend/services/chatbot/llm_service.py:398`, historical-data policy at `:428`, assistant-role summary insertion at `:541`, separate report evidence at `:552`, and matching tool-call IDs at `src/telemetry/backend/services/chatbot/chat_engine.py:660`.

Also executed a cross-language report probe. Transpiled the actual `src/telemetry/webapp/src/lib/api/chat.ts` in memory, called `buildReportHistory` and `generateReport`, captured the resulting request JSON through a fetch stub, and piped that JSON directly into the actual Python `build_messages`. The history contained 12 ordinary turns and a typed tool result with a closing XML delimiter, quote, newline and fake system-role object. Compression received only the two older text turns with their original roles. The final request had one actual system message, an assistant history summary and one intact untrusted tool-data block. The hostile passage round-tripped exactly, and its forged instruction did not become a separate line outside the data block. Quote-heavy success data and error previews stayed within the frontend's 600-character JSON bound. No frontend artifact or cache was written. No residual D failure was found.

### R4. Claim C CONFIRMED for local admission and corpus correspondence

The 45 negative builder probes and positive integer-season control verify the repaired admission boundary. For exact reference, the strict type test is at `scripts/build_rag_index.py:295`, followed by its error at `:296`. The DecisionMemory JSON label is at `src/strategy/inference/decision_memory.py:239` and serialization is at `:240`.

Repeated the read-only corpus comparison against the stabilized files. Each of the four PDF digests matched the source pin and manifest. This time the production-generated chunks were compared with the stored point payloads across all six fields, namely year, document type, chunk hash, text, article and section title. All 2,862 matched exactly, with zero missing or extra payloads. Independently hashing each stored text reproduced its stored chunk hash. All stored vectors were finite and had the manifest's 1,024 dimensions. Embeddings were not recomputed, and official URLs were not fetched again. This closes local correspondence without claiming a fresh external-source attestation.

### R4. Claim E CONFIRMED for the current checkout's prompt paths

Executed all three N31 synthesis entry points through the actual request serializer, supplying hostile N26/N27/N28 summaries as upstream fixture values. The standard `run_strategy_orchestrator`, `run_strategy_orchestrator_from_state` and rich `engine.run_lap` all reached the same hardened constructor and system policy. Every serialized reasoning field round-tripped as labelled JSON. The rich engine also received a real `DecisionMemory` instance with two prior recommendations, and its serialized request retained JSON contingency data plus standalone continuation and counterweight guidance. The test supplied upstream agent outputs and a deterministic HTTP response. It did not execute a new live race or a model inference. The empty dataframe fixture emitted the existing missing-GP scope warning, which did not affect the prompt assertions.

Current call sites are `src/agents/strategy_orchestrator.py:2574` / `:2587`, `:2756` / `:2769`, and `src/strategy/inference/engine.py:280` / `:298`. The rich path reads and passes memory at `src/strategy/inference/engine.py:169` and `:296`.

Started a fresh Python process from the Telemetry checkout, without pytest path setup, and imported the normal strategy/chat endpoints. The backend's production root resolver imported N31 and DecisionMemory from the live parent `src` tree and chat builders from the live submodule. The imported N31 system policy contained the new N26 framing. No import resolved into `.tmp-uv`. The parent-commit code graph was not used as proof of the working-tree behavior.
## Final stabilized-tree disposition

PASS for the requested deterministic re-audit. F1, F2 and F3 are resolved in the reviewed working tree. No residual blocking finding was reproduced. This disposition supersedes the earlier paused verdict and historical finding headings.

| Claim | Final verdict | Evidence and limits |
|---|---|---|
| A | CONFIRMED for the audited prompt-construction contract | N26/N27/N28 reasoning and historical contingencies now retain explicit untrusted JSON framing through N31's actual request serializer. Earlier N29/N30 and Telemetry boundary evidence remains applicable. This is not a claim that every model will refuse every injection. |
| B | CONFIRMED | Successful-tool filtering, real refusal behavior and deterministic hostile-content regressions preserve genuine metrics and exclude forged assistant/error metrics. |
| C | CONFIRMED for local admission and correspondence | Invalid year types and other invalid pins stop before storage access. All four PDF digests and all 2,862 complete source/index payloads match. Fresh official-URL attestation and recomputed embeddings were outside this gate. |
| D | CONFIRMED | Actual endpoint tests and the frontend-to-backend report probe preserve ordinary roles, separate typed tool evidence and avoid system-role promotion during compression. |
| E | CONFIRMED for this checkout | All three N31 synthesis entry points and normal Telemetry imports resolve to the hardened live files. Production model responses, packaged deployment and post-merge behavior were not executed. |

### Completed re-audit checklist

- [x] R1. N26/N27/N28 reasoning survives quotes, backslashes, newlines and fake roles as labelled JSON data in the real request.
- [x] R2. DecisionMemory contingencies remain JSON data while continuation and counterweight guidance remain outside the data.
- [x] R3. Fractional, string, boolean and other invalid years are rejected before Qdrant mutation.
- [x] R4. B, C, D and E have explicit verdicts backed by source inspection and executed local evidence.

The main root selection passed 42 tests. The Telemetry selection passed 64 tests. During final fingerprint comparison, two test files had received formatting changes from outside this audit. Their live contents were re-read, the four prompt integration tests were rerun successfully in 5.92 seconds, and a final comparison of 33 inspected source, test, provenance and verification files showed no further changes. No production source changed during this re-audit. The integer-pin behavior was exercised through the builder in memory rather than running the pin test file's filesystem-writing fixtures.

### Remaining unverified work

The model behavior limitations documented in `openspec/changes/harden-untrusted-content-prompts/verification.md` remain. Earlier N30 attempts exhausted output budgets before the documented successful completion. Telemetry final-answer quality and N31 structured-output behavior remain inconclusive for that LM Studio run. No such call was repeated here, and a stub response is not evidence that a real model complied.

The full-suite, Python 3.12, frontend build, lint and security results in `verification.md` are prior evidence, not fresh executions by this re-audit. Required Telemetry integration, parent gitlink promotion and green main-branch checks remain outside this local gate, as recorded by unchecked tasks 3.3 and 5.1-5.3. This report does not authorize closing issue #227 or claim that deployment has occurred. No code, tests, OpenSpec plans, source data, git history or external project records were edited by the reviewer.

### What I tried to break but could not

Quotes, CR/LF, backslashes, fake role objects and copies of trusted guidance could not escape the repaired N31 JSON values or create new API roles. Hostile DecisionMemory triggers could not replace the standalone continuation or counterweight instructions. Fractional, textual and boolean seasons could not reach Qdrant directory, deletion or client operations. The checked metric-extraction cases could not convert error or assistant text into strategy evidence. The report flow could not promote typed tool data into system instructions, even after history compression. Current source chunks and stored index payloads remained identical.

## Final addendum: incremental source-version guard

**CONFIRMED.** `scripts/build_rag_index.py:329-364` compares manifest and current document keys `(doc_type, year)` plus source hashes. Changed or removed years fail; adding a year remains allowed for a normal incremental build, while `--manifest-only` rejects additions. The check runs after trusted-pin validation at `:1015-1018` and before legacy-storage inspection, `qdrant_path.mkdir` and `QdrantClient` at `:1025-1038`. Existing non-empty storage with no manifest is refused at `:1025-1032` with a force-rebuild instruction.

The focused `tests/rag/test_fia_source_policy.py` run passed **9 tests**. Its two parameter cases at `tests/rag/test_fia_source_policy.py:106-174` use a new PDF digest that matches its updated FIA pin, then prove both normal and manifest-only builds reject the old-manifest mismatch before client creation, leave the Qdrant path absent, and preserve the old manifest digest. This confirms interaction with the earlier pin gate: a valid new pin passes provenance checking, after which the version guard rejects mixing it with the old index. The same focused run confirms an unpinned local PDF is rejected before Qdrant opens.

Additional bounded probes exercised the guard's source-set matrix: unchanged and newly added years passed normal incremental validation; newly added years failed manifest-only validation; changed and removed years failed with `--force-rebuild`. A builder-path probe with a valid pin and a sentinel file in existing manifest-less storage failed before client creation and preserved the sentinel bytes. Source inspection confirms `force_rebuild` bypasses the old-manifest comparison, while `_validate_trusted_sources` still runs first.

README instructions at `src/rag/README.md:110-115` and the FIA corpus scenario at `openspec/changes/harden-untrusted-content-prompts/specs/fia-corpus-provenance/spec.md:24-26` state the rebuild requirement for edition changes.

**REFUTED:** no defect found in this incremental-source-version guard or its focused test. I tried unchanged/additional/removed/changed source sets, manifest-only updates, valid new pins against an old manifest, and legacy storage without a manifest. These checks did not reach Qdrant on rejected inputs or alter the saved manifest/storage evidence.
