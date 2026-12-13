# Proposal

## Why

The f1-strat wizard already supports consecutive runs, but it starts a fresh Python process for each simulation. Model and provider clients are discarded at process exit, so repeated users pay the initialization cost again. Issue #235 supplies a modular one-run path that can now run inside a persistent worker.

Keeping that worker alive also extends the lifetime of the local Qdrant lock. The worker must release that lock between runs while retaining reusable embedding and model weights, so a separate chat or CLI process can use the shared store.

## What Changes

- Start one simulation worker lazily after a run selection passes the existing 2025 preflight.
- Reuse the worker for sequential runs with the same provider. Stop it and start a clean worker when the provider changes.
- Use a private multiprocessing Pipe for small validated requests and results. Keep model objects, DataFrames and Rich objects inside the worker.
- Create fresh replay, radio, decision-memory, summary and render state for each run.
- Close the cached local Qdrant client after a simulation, retain the embedding model, and reopen the store lazily for a later RAG query.
- Return correlated per-run status, prewarm health, lap-status counts, worker health and timing markers; f1-strat must not infer a clean run from process status alone.
- Do not cache missing, unreadable or empty driver data, and invalidate cached successful data when its file changes.
- Preserve the one-shot fallback only if the worker fails before the parent starts sending RUN. Retire a dead or silent worker after the progress deadline and do not retry an uncertain request.
- Measure a cold run and five subsequent warm runs for no-LLM, OpenAI and LM Studio selection paths. Rich-mode measurements use deterministic provider transport doubles and make no live calls.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- strategy-cli-execution: Replace a fresh f1-sim subprocess for each f1-strat run with a persistent per-provider worker while preserving the standalone one-shot PMV path.
- strategy-cli-season-support: Keep f1-strat's 2025 validation before model loading while dispatching validated runs to the worker instead of passing them to f1-sim.

## Impact

Changes are limited to the f1-strat menu and runner, the new worker/session implementation, the existing modular simulation path, the cached local RAG retriever lifecycle and retryable menu data lookup. The standalone f1-sim command, public console-script mappings, protected scripts/run_simulation_cli.py and strategy algorithms remain unchanged. No dependency is added. Tests cover Windows spawn and Pipe lifecycle, actual provider selection, accurate run results, race-state isolation, Qdrant release/reopen, real local parity and measured warm-start performance. The CLI guides, install instructions and strategy pipeline documentation will be updated.
