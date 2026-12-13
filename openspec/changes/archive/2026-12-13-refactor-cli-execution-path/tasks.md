# Tasks

Implementation starts only after approval of this plan. Use the [execution contract](specs/strategy-cli-execution/spec.md) and the [parity protocol](design.md#deterministic-parity-protocol) throughout.

## 1. Capture the protected baseline

- [x] 1.1 Record the current PMV file hash and public command targets. Run `python -m pytest -q tests/cli` and capture the wrapper arguments for single-driver and H2H launches before extraction.
- [x] 1.2 Build a local comparison harness that blocks network access and downloads before imports. Wrap the real `engine.run_lap` before the PMV binds it. Verify the harness detects even a caught connection attempt and every supported LLM client constructor, and fails on missing assets.
- [x] 1.3 Run the harness with the current `origin/main`/`origin/dev` source tree and the preserved local data directory passed independently. Capture single-driver and `--rival VER` runs in separate processes. Record the PMV and pit config hashes, effective Melbourne traversal, environment and input hashes, ordered decisions, visible rows, detail, counters, digest and exit status. Require three successful laps, zero client constructions and zero network attempts.

Run the Phase 1 command below from the implementation worktree with `code_root` set to the active tree matching `origin/dev` and `asset_root` set to the preserved local asset checkout. Keep the current `position_projection.py` PMV-relative config lookup working by placing the identical `model_config.json` at its source-relative path inside the ignored worktree data folder; pass all other assets through `--data-root`. Run it again with `--rival VER` for H2H. The harness supplies `--no-llm`.

```text
python -B -X utf8 tests/cli/pmv_baseline.py --source-root "$code_root" --data-root "$asset_root/data" --raw-dir "$asset_root/data/raw/2025" --featured "$asset_root/data/processed/laps_featured_2025.parquet"
```

Use the same argument list below for the PMV and candidate, resolving the data paths from the asset checkout. Append the profile and optional rival as specified in each check. Run rich cases only inside the guarded harness with doubles installed.

```text
Melbourne NOR McLaren --year 2025 --laps 5-7 --interval 0 --no-first-run --no-real-radios --radio-every 0 --raw-dir data/raw/2025 --featured data/processed/laps_featured_2025.parquet
```

## 2. Build the independent simulation under scripts/cli

- [x] 2.1 Isolate setup in `setup_run.py`. Test explicit provider over environment or dotenv, then the `lmstudio` fallback. Check the displayed mode, profile-specific prewarm and stream restoration. With `--no-llm --provider openai`, assert unchanged provider state and zero LLM clients.
- [x] 2.2 Load validated paths in `race_data.py`. Verify yearly augmentation, tyre allocation and a single replay with the canonical driver, team, interval and inclusive bounds for one lap, a range and all laps.
- [x] 2.3 Initialize radio once in `radio.py`. With local fixtures, check corpus priority on silent laps, safety-car persistence and release, and synthetic events only on lap 6 for laps 5-7 at cadence 2 when disabled or unavailable. Assert a warning on load failure.
- [x] 2.4 Implement `laps.py` using the shared state builder and engine. Test one call and one memory record per successful lap, prior history for changed calls and rival lookup without extra inference. Assert no call or record outside the range or for DNF and INCOMPLETE rows.
- [x] 2.5 Render outcomes in `render.py` and accumulate the digest in `summary.py`. Check one header, scrollback rows, bounded Live detail and the digest after Live closes. Inject a lap 6 exception and require ERROR, no retry, lap 7 recovery, the final diagnostic and exit 0.
- [x] 2.6 Compose one validated run in `simulate.py`. Run twice in one process after seeding the first run with a changed call and an active safety car. Assert fresh replay, tracker, decision memory, counters and panel. Interrupt during Live and check cleanup, one notice, exit 130 and no traceback.

## 3. Integrate without changing public routing

- [x] 3.1 Extract the existing preflight in `scripts/f1_sim.py` for both commands. Test help and version (0), invalid GP, driver, team, rival, laps, unsupported year and unverifiable or mixed-season files (2) before runner or strategy imports. Cover offline mode, first-run ordering and custom paths.
- [x] 3.2 Wire `python -m scripts.cli.simulate` to the validated namespace and document it in `scripts/cli/README.md`. Run the documented offline example with PMV imports forbidden. Confirm that `f1-sim` still delegates to the PMV and both `f1-strat` modes start exactly one wrapper subprocess with the baseline arguments.
- [x] 3.3 Exercise each measurement script in a fresh guarded process with temporary outputs and its own instrumentation installed before the current PMV import. Pass the offline baseline to `llm_cost_probe.py` and check JSON samples 5, 6, 7. Run `measure_llm_windows.py` with `--no-llm --sim-arg=--no-real-radios` on Melbourne 2025 NOR/McLaren windows 5-6 and 7-7 with VER on the second. Verify rival forwarding, three correctly attributed JSONL rows and zero provider calls in both tools.

## 4. Demonstrate deterministic parity

- [x] 4.1 Install deterministic doubles keyed by lap and role for provider-backed agents and orchestrator synthesis before rich startup. Verify real shared dispatch, prompt construction, recommendation assembly, profile-specific prewarm calls, unmatched attempts and attempted provider traffic.
- [x] 4.2 Run each current-PMV/candidate pair twice in fresh processes using the fixed arguments above and `PYTHONHASHSEED=42` set before startup. Cross `--no-llm` and guarded `--provider lmstudio` with and without `--rival VER`. Require exactly one inference and one successful row on each of laps 5, 6 and 7, the expected rival column, `Run complete`, `All 3 lap(s) OK` and exit 0.
- [x] 4.3 Compare captured and actually rendered fields within each pair and recompute counters from rows and agent outputs. Normalize only execution durations and terminal transport. Prove the comparison rejects missing or unreadable summaries, diagnostics, swapped cells, absent Live updates, changed race times, altered decisions, missing rows and ERROR rows even at exit 0.
- [x] 4.4 Repeat the offline example on both paths with `--laps 1-40` in a forced interactive Rich terminal at height 20. Check that all history rows remain in scrollback, each successful lap updates only the current detail panel, the spinner advances, and the final digest remains readable.

## 5. Hand off to #237

- [x] 5.1 Recheck the PMV hash and public targets against phase 1. Run `python -m pytest -q tests/cli` and attach the four comparisons, terminal evidence and any discrepancies to the review. Missing or unstable runs block a parity claim.
- [x] 5.2 Document the validated one-run call and state lifetime for #237 with the two-run test as evidence. Leave warm sessions, boot targets and the deferred #238 packaging work outside this change.

**Stop before any public entry-point change.** Parity evidence and separate explicit approval are required for a future routing decision. No switch is part of #235.
