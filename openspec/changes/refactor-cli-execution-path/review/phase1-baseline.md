# Phase 1 baseline review

## Scope

Verify the protected PMV on local Melbourne 2025 data and try to make the harness accept a degraded run. The PMV source and its configuration remain unchanged.

## Findings and corrections

| Finding | Correction |
|---|---|
| A one-time circuit lookup could pass while a later inference used the generic pit traversal. | Capture the race context on every inference through both rich and no-LLM dispatch. Require Melbourne and the configured traversal on laps 5, 6 and 7. |
| Replacing measured durations after Rich rendered the panel left width-dependent borders and spacing in the comparison. | Normalize elapsed wallclock fields and Rich box padding while retaining race lap times and visible content. |
| Empty strategy decisions, thin rows, empty detail panels and H2H headers without visible rival data could pass the baseline check. | Require each row to contain its measured lap time and decision, each panel to contain lap and pace content, and H2H data to match and render the selected rival for every lap. |

## Baseline correction

The recorded baseline used the local `main` checkout at `8014694c`, four commits behind `origin/main`. Its raw PMV file SHA-256 and the current task worktree's raw PMV SHA-256 both equal `402ef4cfb5fe3c0b12d3d978a8f2345aba5b008a5df2a0b4f19ed3d8749d9e01`. `git diff` against both remote refs is empty. The `5b1cd689...` value is the normalized Git blob hash, not the raw checkout-file hash. The PMV itself was unchanged; rerun the baseline and matrix with the current source tree and local data passed separately so shared source imports also match current `dev`.

### Earlier baseline runs

Both protected PMV runs completed from the asset-owning local `main` checkout with a network guard installed before project imports. They are retained for diagnosis; rerun them using the current source root to verify the shared imports as well as the unchanged PMV.

| Run | Laps | Calls | Rows | Panels | Decisions | Traversal | LLM clients | Network attempts | Exit |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| Single driver | 5–7 | 3 | 3 | 3 | `STAY_OUT` on all laps | 15.74045 s | 0 | 0 | 0 |
| H2H with VER | 5–7 | 3 | 3 | 3 | `STAY_OUT` on all laps | 15.74045 s | 0 | 0 | 0 |

Each run captured the correct per-lap Melbourne race context. H2H rendered VER with position and gap on each lap. The PMV SHA-256 was `402ef4cfb5fe3c0b12d3d978a8f2345aba5b008a5df2a0b4f19ed3d8749d9e01`; the pit configuration SHA-256 was `41dd673a93fb30743890aebbdc60b13fa64979e3cad00650c5bf1ca4b08702a6`.

The focused baseline, setup, data and radio checks passed 33 tests. Ruff and formatting passed. Strict OpenSpec validation passed with the baseline guard additions and will be repeated with the completed change.

## Break attempts

- Point the asset root at a checkout without the pit configuration while leaving the data root populated. The harness rejected it before capture.
- Return the generic 20-second traversal or omit the Melbourne lookup. The guard tests rejected both.
- Omit a strategy action or reduce a history row to the lap number. The harness rejected the capture.
- Use timing values with different widths. Canonical display text matched while a changed race lap time still differed.
- Declare H2H but omit matching rendered rival data. The harness rejected the capture.

The two baseline runs still emit existing FastF1 quality warnings and a FuelEffect extrapolation warning for N06. These were present in the protected path and remain outside #235.

## Current source baseline

The rerun used source commit `1eeae533` at current `origin/dev`, with race and model assets from the preserved local `main` data directory. The working-file PMV SHA-256 matched both `origin/main` and `origin/dev` at `402ef4cfb5fe3c0b12d3d978a8f2345aba5b008a5df2a0b4f19ed3d8749d9e01`; the pit config SHA-256 was `41dd673a93fb30743890aebbdc60b13fa64979e3cad00650c5bf1ca4b08702a6`. `position_projection` reads that config relative to the source checkout, so the isolated worktree held an ignored copy with the same hash. The main checkout was not modified.

Both runs used Python 3.11.14 on Windows 10 build 26300, CPU inference, `PYTHONHASHSEED=42`, Python/NumPy/Torch seed 42, and a 200-by-50 Rich terminal. Package versions were pandas 2.3.3, NumPy 1.26.4, PyArrow 23.0.1, Torch 2.13.0+cu130, Rich 14.3.3, Transformers 5.13.1 and XGBoost 3.2.0.

| Input | Files | SHA-256 or revision |
|---|---:|---|
| 2025 raw Parquets | 96 | `8b60640bcb2491d5b53edced9572a865bfc5fe1df3e1a2734693f395a595dd92` |
| Local models | 76 | `1b2709923ac931f3a8774c15ebdb9b6d1e75565b68a5fd9575dbc4b95b450e11` |
| Processed assets | 122 | `9fd424c88b248eaa717507b42b4bb17d37a904c1b7643d9f25f04ef099ebcfcc` |
| RoBERTa cache | 6 | `e2da8e2f811d1448a5b465c236feacd80ffbac7b`, `6b044f26b4309b3e30f8043a7cffcb82d18d9d42c2aefd7099c2630080e00ec4` |
| BERT NER cache | 4 | `4c534963167c08d4b8ff1f88733cf2930f86add0`, `c5327a028671d523177d9e99598e74933a641fff7ff7cd7bdcee3917bd48bd8d` |

| Run | Laps | Calls | Rows | Decisions | H2H rival | Traversal | Clients | Network | Exit |
|---|---|---:|---:|---|---|---:|---:|---:|---:|
| Single | 5–7 | 3 | 3 | `STAY_OUT` x3 | -- | 15.740450000000003 s | 0 | 0 | 0 |
| H2H | 5–7 | 3 | 3 | `STAY_OUT` x3 | VER at P2 on all laps | 15.740450000000003 s | 0 | 0 | 0 |

Each run returned `All 3 lap(s) OK`. The H2H rival cells displayed `P2 INT/5 +1.8s`, `P2 INT/6 +1.1s` and `P2 INT/7 +0.4s`. All result cells and the full summary were captured from Rich's emitted output.
