# Design

## Context

The [proposal](proposal.md) covers Phase C of #232 as revised on 2026-12-12. The [P4 assessment](../../../documents/audits/assessments/p4-cli.md) identifies early imports (C-02) and mixed responsibilities (C-03). Its duplicate skeleton predates #236 and #239. The following references use `origin/main` at `483a80e`. The relevant sources and tests match the planning base `1eeae533`.

| Evidence | Constraint |
| --- | --- |
| `scripts/f1_sim.py` lines 186-357 and `scripts/cli/runner.py` | Validation precedes the PMV import. Both wizard modes build one wrapper command. |
| `scripts/run_simulation_cli.py` lines 1345-2074 | One function owns the entire run. Its shared inference, output and failure behavior are the reference. |
| `scripts/llm_cost_probe.py` and `scripts/measure_llm_windows.py` | Both wrap the engine before importing the PMV parser and runner. The PMV binds the imported function at module load. |
| `tests/cli/test_provider_precedence.py` and `test_prewarm_covers_the_radio_models.py` | Existing checks inspect PMV source or helpers. They cannot establish candidate behavior. |

## Goals / Non-Goals

Exercise the [execution contract](specs/strategy-cli-execution/spec.md) through a real module command with independently testable stages. Keep the public launchers, direct consumers, protected source, agent internals and shared engine contracts stable.

Exclude a second monolith, new public flags, season expansion, engine rewrites, boot budgets, warm menu sessions (#237), package moves and entry-point migration (#238).

## Decisions

### Invocation and preflight

Use `python -m scripts.cli.simulate` from the repository root. This keeps the candidate explicit without registering another command or introducing a runtime switch. Leave `scripts.cli.runner` responsible for menu subprocesses.

Extract the existing parse and validation portion of `scripts.f1_sim.main` into one lightweight function in that module which accepts an argument list and returns the validated namespace. Keeping the helpers there preserves the import surface exercised by `test_menu_input_hardening.py`. A second parser would duplicate the season and cache checks. The public main keeps its late PMV import, `_runner_arguments` conversion and delegation. The candidate consumes the validated namespace directly, without rewriting process arguments or importing the PMV.

Preserve early help and version exits, status 2 diagnostics, GP and lap syntax checks, 2025 selection before data access, first-run ordering and final checks of both resolved paths. Require 2025 raw metadata and a nonempty featured file with 2025 on every row. Preserve custom paths, canonical driver and team, rival validation and complete-lap range checks. Pass the checked paths through without a second bootstrap. Keep this policy out of direct research calls to the engine.

### Ownership within a run

Use small functions for transformations and per-run objects only for mutable state. Keep the command module light until validation succeeds. Organize the following responsibilities under `scripts/cli/`.

| Responsibility | Inputs and result |
| --- | --- |
| Setup | Resolve the mode before creating agents. An explicit rich flag overrides `F1_LLM_PROVIDER`, including dotenv, then the fallback is `lmstudio`. Display the effective value. Offline mode ignores the flag and never writes the provider or creates LLM clients. |
| Data | Read the checked parquet through `augment_featured_laps` with the selected year. Construct one `RaceReplayEngine` with the race directory, driver, team and interval. Resolve inclusive bounds and tyre allocation. |
| Radio | Initialize the selected corpus and Whisper model once unless disabled. Preserve the warning and synthetic fallback on failure. A loaded corpus suppresses synthetic events even on silent laps. Otherwise use only the configured positive cadence. |
| Lap processing | Own replay, guards, state construction and one engine call. Return a lap outcome with recommendation, returned outputs, display data or status, and timing. |
| Rendering | Own the console, header, history, latest panel and Live lifetime. Consume outcomes without invoking agents. |
| Summary | Accumulate action and error buckets, timing samples, positions, compound switches, final tyre state, best and worst race laps, pit calls, regulation use and radio alerts. Render the digest and errors after Live closes. |

Preserve prewarm order after radio setup. Warm pace and the radio pipeline in both profiles. Only rich warms the shared tyre, situation and pit singletons. Preserve UTF-8 output, scoped stream suppression and the narrow Windows reader-thread decode filter. Restore temporary hooks and streams on all exits. Keep Ctrl+C handling at the simulation boundary with one notice and status 130.

### Lap lifecycle

Allocate a new replay, `RaceControlStateTracker`, `DecisionMemory`, summary and display state for every invocation. Skip laps before the lower bound and stop after the upper bound. Missing driver means DNF. Missing position, tyre life or lap time means INCOMPLETE. Both emit a status row without touching inference, tracker, memory or timed-lap count.

For each eligible lap build a fresh state with `src.agents.race_state_builder.build_race_state`. Attach corpus messages, ingest race control and apply the tracker's safety-car injection before synthetic events. Match the selected rival by code for display only. Preserve the missing-rival placeholder.

Capture the prior memory block, call `src.strategy.inference.engine.run_lap` once with state, augmented frame, lap data, profile and run memory, then record the returned recommendation once. Reuse its agent outputs for detail and counters. Show the prior block only when present and the call changed. A recoverable inference exception emits ERROR, records elapsed time and diagnostic detail, honors verbose mode and continues without retry. Preserve normal return after such errors. DNF appears in the action mix. INCOMPLETE has its own bucket but the PMV omits it from the printed mix.

### Terminal behavior

Adapt only the necessary presentation helpers into focused candidate code. Importing PMV helpers would load the reference runner and its process-level side effects. Keep the history header outside Live. Send each headerless row and any memory explanation through `live.console.print`. Live holds only the latest fixed-height detail and optional spinner at the existing four refreshes per second. Preserve rival placement, rich plan details, offline suppression of placeholder pace and risk, and the last valid panel across errors.

### Direct consumers

Keep both tools on `scripts.run_simulation_cli._parse_args` and `run`. Migrating them would change what they measure. In separate fresh processes install their actual instrumentation before the PMV import. Run the cost probe with offline passthrough and temporary output. Exercise the window recorder across two windows with its wrapper installed once. Verify parsed flags, rival propagation, sample counts and JSON/JSONL records without paid execution or writes to normal reports.

### Deterministic parity protocol

1. Use the current implementation checkout matching `origin/main` and `origin/dev` as the Phase 1 source root. Pass the preserved local asset checkout's `data` directory separately as `--data-root`. Record the current revision, protected PMV hash, locked environment, device, model hashes and data hashes. Use the same source, assets and dependency environment for both paths. Set `PYTHONHASHSEED=42` in each child process before Python starts. Set UTF-8, width 200, fixed terminal height, no color, zero interval and seeds of 42 for Python, NumPy and the active tensor runtime. Disable downloads and network access before imports.
   The production traversal lookup resolves `data/models/pit_prediction/model_config.json` relative to the imported `position_projection.py`, not through `F1_STRAT_DATA_ROOT`. The isolated worktree therefore needs this one unchanged config at its source-relative path; keep all other local data under `--data-root` and leave the main checkout untouched. Record the effective config path, its SHA-256 and the value returned by `traversal_seconds("Melbourne")`. A missing config, a missing Melbourne value or the generic 20 s fallback blocks the baseline and any parity claim. Missing local assets also block parity. Ordinary CI skips do not count as evidence.
2. Launch fresh child processes for `python scripts/run_simulation_cli.py` and `python -m scripts.cli.simulate` with the same argument tail below. Also smoke the public wrapper separately. Cross single and `--rival VER` with offline and deterministic rich for four pairs. Repeat each pair to detect unstable baselines.

```text
Melbourne NOR McLaren --year 2025 --laps 5-7 --interval 0 --no-first-run --no-real-radios --radio-every 0 --raw-dir data/raw/2025 --featured data/processed/laps_featured_2025.parquet
```

3. Append `--no-llm` for offline runs. Use real local prediction and fail on any LLM client construction. For rich append `--provider lmstudio` only inside a guarded test launcher. Install deterministic typed doubles for provider-backed agent calls and `engine._get_orchestrator_llm().invoke` before execution. Key responses by lap and role to avoid thread-order dependence. Keep real replay, shared dispatch, prompt construction, recommendation assembly and rendering. Reject unmatched requests and record any attempted connection as failure even if caught by the CLI.
4. Wrap the real engine before either runner binds it. Capture lap number, profile, pre-call history, recommendation fields, scores and conditional outputs. Observe ordered console rows, detail updates and final summary without changing PMV source. Derive expected counters independently from returned outputs and rows. Compare each path to these totals and to its peer.
5. Capture both structured renderables and the text Rich actually emitted in forced interactive terminal mode. Check visible header and row cell order, every required summary field, diagnostics, Live updates and panel content. Normalize only line endings, terminal control sequences, spinner redraws and measured execution durations. Preserve race lap times, best and worst laps, intervals, scores, confidence, tactical fields, reasoning and row order.
6. Require calls and successful rows for laps 5, 6 and 7 exactly once, no ERROR, `Run complete`, `All 3 lap(s) OK` and exit 0. Retain the first differing field and lap on failure. Separately exercise DNF, INCOMPLETE, exceptions, radio fallback, changed memory and interruption with controlled fixtures. Inspect a local offline 1-40 run in a short terminal for repainting.

## Risks / Trade-offs

- Shared preflight extraction could change public behavior. Run existing launcher and invalid-input tests with import sentinels and compare forwarded arguments before accepting the extraction.
- Parallel presentation helpers can drift. Compare output to the pinned PMV and investigate differences before updating any reference.
- Exit 0 can hide failures. Check call counts, rows and summary independently. Treat nondeterministic references or a network attempt as failed verification.
- Model clients are process-cached. The opt-in command runs once per process; the warm loop in #237 must keep the provider fixed for the process or rebuild cached clients before switching.

## Migration Plan

Review the phases in [tasks.md](tasks.md) in order. The public mappings stay on `scripts.f1_sim:main` and `scripts.f1_cli:main`. If parity fails, keep the PMV active and isolate the failing phase. The candidate can be withdrawn by removing its additive modules and reverting the preflight extraction without data migration.

No behavior decision remains open for #235. A future switch requires separate approval after parity. Phase E can consume verified run boundaries in #237.
