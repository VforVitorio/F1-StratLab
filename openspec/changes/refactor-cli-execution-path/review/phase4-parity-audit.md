# Phase 4 parity review

## Adversarial findings and corrections

| Finding | Correction |
|---|---|
| A capture could pass with `Status` and `Actions` values swapped, or with a `RuntimeError` diagnostic appended to the output. | Parse each emitted summary row as a label/value pair and compare the complete mapping to the captured summary. Reject error and exception diagnostics anywhere in the output. Regression tests reproduce both mutations. |
| The 1–40 check used Rich's non-interactive path and accepted too few Live updates. | Force terminal and interactive mode at height 20. Require 40 visible scrollback rows, 72 Live updates, one start and completion update per inferred lap, progress for every lap, and detail content matching each captured panel. |
| The no-client guard counted only `ChatOpenAI`. | Reject construction of `ChatOpenAI`, `openai.OpenAI` and `openai.AsyncOpenAI`; retain the socket and subprocess guard. |
| Structured rows could mask displayed cells moved under the wrong columns. | Capture Rich's emitted row text, parse with the table's actual widths and padding, and compare the visible lap-time and decision cells in their columns. |
| Malformed typed doubles could throw before being recorded, with the caller catching the exception. | Record every role attempt before payload access. Nine malformed-key, type and lap cases now fail evidence closure even when the caller catches the original error. |
| Rich prewarm was replaced by a no-op without recording the requested mode. | Record the selected prewarm mode in parity captures. Offline runs use the real local prewarm and radio-pipeline check. Rich local model initialization is skipped because typed doubles supply those responses; `test_setup_run.py` checks the real profile-specific prewarm routing. |

A same-process provider switch after model clients are cached can leave the next run using the earlier provider. The new public command runs once per process. The warm loop in #237 must select one provider for that process or rebuild cached clients before switching. This boundary is documented in the CLI README and OpenSpec requirement.

The audit also reproduced two execution-path defects. A NaN tire estimate could print an `OK` row and abort before later laps or the summary. Rendering now prepares the row and detail panel before printing, converts preparation failures into one `ERROR` row, and continues. With a NaN on lap 5, lap 6 runs and the summary reports one error with exit 0. In offline mode, preflight now restores only `F1_LLM_PROVIDER` after reading dotenv, preserving other data-path settings.

## Current PMV parity matrix

The protected PMV file bytes match `origin/main` and `origin/dev`. Source code and local data were supplied separately. Each capture used `PYTHONHASHSEED=42`, Python, NumPy and Torch seed 42, CPU execution, offline guards and no live provider calls.

| Profile | Mode | Decisions on laps 5–7 | History and detail |
|---|---|---|---|
| Offline | Single | `STAY_OUT` x3 | 3 visible rows, 3 panels |
| Offline | H2H with VER | `STAY_OUT` x3 | 3 visible rows, 3 panels, rival values on each lap |
| Rich deterministic | Single | `STAY_OUT`, `PIT_NOW`, `STAY_OUT` | 3 visible rows, 3 panels, N28/N30 and memory on lap 6 |
| Rich deterministic | H2H with VER | `STAY_OUT`, `PIT_NOW`, `STAY_OUT` | 3 visible rows, 3 panels, rival values on each lap |

Each of the four cases ran twice for each path. All 8 PMV/candidate comparisons and both repeatability checks passed across 16 fresh captures. The configured Melbourne traversal was `15.740450000000003` seconds. Every run had one inference and row per requested lap, exit 0, zero client constructions and zero network attempts. The rich path exercised shared dispatch, prompt construction, Monte Carlo, recommendation assembly and typed role responses.

## Interactive long run

Both paths ran Melbourne laps 1–40 through forced interactive Rich output at height 20. Each retained 40 history rows, completed 36 inferences, made 72 Live updates, showed each current detail panel, advanced the spinner through lap 40, and displayed the same final digest. The summary status was `All 36 lap(s) OK`. Four source rows were `INCOMPLETE` and were skipped by both paths. No inference error, client construction or network attempt occurred.

The capture checks the interactive Rich rendering path in memory. It does not claim an OS-level pseudo-terminal session.

## Direct measurement consumers

`llm_cost_probe.py` recorded samples for laps 5, 6 and 7. `measure_llm_windows.py` wrote three rows for windows 5–6 and 7–7, forwarding VER to the second window. Both ran in fresh guarded processes through the current PMV import with the offline profile. Each reported zero client constructions, provider calls, network attempts and tokens.
