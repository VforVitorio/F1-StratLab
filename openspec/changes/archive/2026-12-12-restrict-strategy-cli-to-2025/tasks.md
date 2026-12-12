# Tasks

## 1. Enforce the strategy season at the public CLI

- [x] 1.1 Add the unsupported-season check to the public f1-sim wrapper immediately after argument parsing and before picker imports or race-data reads; verify with a sentinel test that unsupported input exits through argparse with status 2 before the loader or simulation runner is called.
- [x] 1.2 Cover 2023, 2024, 2026, an arbitrary non-2025 year, and --no-llm variants; verify every case reports that strategy CLI supports 2025 only and performs no data/model/provider setup.
- [x] 1.3 Verify the default and explicit 2025 paths still reach the runner, preserve --raw-dir and --featured overrides, and f1-strat single-driver and H2H launch commands pass 2025 and preserve the rival.
- [x] 1.4 Reject Grand Prix path separators and traversal before loading race data. Verify the raw metadata year and every featured Year value before importing the runner. Report unverifiable inputs through argparse and check again after any first-run download.
- [x] 1.5 Regress both inputs from 2024, each mismatched raw/featured combination, mixed featured years, unverifiable inputs, Grand Prix traversal, and valid 2025 overrides. Run the focused CLI regressions and Ruff.

## 2. Update the CLI documentation and season boundary

- [x] 2.1 Update the f1-sim --year help and the relevant installation and CLI documentation to state the 2025 strategy limit; verify every documented product command matches the implemented diagnostic and supported path.
- [x] 2.2 Clarify that the supported product entry point is f1-sim while the protected PMV runner remains outside this issue's contract; verify no documentation implies that telemetry or replay is restricted to 2025.

## 3. Verify the integrated behavior

- [x] 3.1 Run the focused CLI regression tests and relevant f1-strat launcher tests; verify supported and rejected argument paths.
- [x] 3.2 Run one real 2025 f1-sim lap with --no-llm, --no-first-run, and cached local data/model assets; verify a real strategy recommendation is produced without LLM API calls or an automatic data download.
- [x] 3.3 Run the relevant historical telemetry and replay checks for an available non-2025 season; verify those paths remain available and run_lap has no product-CLI season guard.
- [x] 3.4 Run the full required CI checks on the PR integration result and verify the OpenSpec change validates.

## 4. Independent final review

- [x] 4.1 Have an independent Astra reviewer inspect the final diff, issue acceptance criteria, test results, and real-path evidence; verify no missed early-load path, unsupported-year bypass, or unrelated surface restriction remains.
