# Proposal

## Why

Issue #227 remains open because external FIA text, radio and race-control messages, and tool results reach several model prompts with inconsistent trust framing. Some paths label the data, while other prompts or history summaries can present it without provenance or elevate derived text into instruction-level context.

## What Changes

- Add consistent, source-aware framing for untrusted evidence in active RAG, radio/RCM, orchestrator, and chat-summary prompts. Preserve the evidence text while stating that embedded instructions cannot change policy or authorize tool calls.
- Preserve untrusted provenance through report generation and chat-history compression instead of converting tool-derived content into trusted assistant or system instructions.
- Verify and document the FIA PDF sources represented by the local RAG corpus. Keep the existing official-domain download boundary and record any manual-file exception with its source and hash.
- Add regression checks for the prompt payloads, the summary/history paths, and corpus provenance. Exercise a local model adversarial case when a local provider is available; make no paid LLM calls.

## Capabilities

### New Capabilities

- `llm-untrusted-content`: Prompt consumers preserve provenance and treat external text and tool output as evidence, not instructions.
- `fia-corpus-provenance`: RAG documents are traceable to approved FIA sources before they are trusted as regulation evidence.

### Modified Capabilities

None.

## Impact

Root runtime paths include `src/rag`, `src/agents/rag_agent.py`, `src/agents/radio_agent.py`, `src/agents/strategy_orchestrator.py`, and `scripts/build_rag_index.py` / `scripts/download_fia_pdfs.py`. The Telemetry submodule's chatbot summary, direct chat prompts, report-history construction, and tests may also need updates. No public API or response schema change is intended. Notebook and legacy files remain read-only; the implementation plan must confirm they are not active runtime prompt sources before excluding them.
