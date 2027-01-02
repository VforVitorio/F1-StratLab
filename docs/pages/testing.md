# Testing & QA

F1 StratLab keeps the pull-request gate fast without deleting the tests that
need real data, expensive measurement, or an external service. The gate runs
the hermetic tiers in parallel; scheduled and local commands cover the rest.

## Run the suite

```bash
# The fast PR-equivalent gate
uv run pytest -v -n 4 --dist=loadfile \
  -m "not data and not slow and not network" \
  --cov=src --cov-report=term-missing

# The complete collected suite
uv run pytest -v -n 4 --dist=loadfile \
  --cov=src --cov-report=term-missing
```

## PITWALL real-path trace

Issue #1252 has a local trace for one measured Lusail 2025 tick. It captures
one message from the live Arcade TCP server and the real `/api/tick`,
`/api/bulk`, `/api/live`, and `/api/agents` responses. The JSON report records
the complete wire message and each sequence. Check the rendered DATA and
AGENTS pages separately in a browser.

Build the bundle, then choose unused loopback ports. In one PowerShell window,
launch the no-LLM replay:

```powershell
Push-Location src/pitwall/ui
npm run build
Pop-Location

$env:F1_STREAM_PORT = "55998"
$env:F1_PITWALL_BROWSER_PORT = "55999"
$env:OPENAI_API_KEY = ""
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
uv run f1-arcade --viewer --year 2025 --round 23 --driver NOR --team McLaren --strategy --no-llm
```

Raise playback to 8x with five Up-arrow presses. In two other windows, set the
same ports and start both captures with one fresh run ID. Run them at the same
time so the pages can be matched to the wire sequence.

```powershell
$env:F1_STREAM_PORT = "55998"
$env:F1_PITWALL_BROWSER_PORT = "55999"
uv run python scripts/trace_pitwall_real_path.py --run-id 1252-lusail-nor-l7-run1
```

In the third window, run the Playwright page probe:

```powershell
node src/pitwall/ui/scripts/trace-live.mjs `
  http://127.0.0.1:55999 1252-lusail-nor-l7-run1 7 Lusail NOR
```

It saves the API responses, rendered page text, console errors, and screenshots
beside the report. After both capture commands finish, verify the files
together:

```powershell
uv run python scripts/verify_pitwall_trace.py --run-id 1252-lusail-nor-l7-run1
```

The verifier checks the five sequences, strategy action, DATA values, browser
errors, and screenshot files, then writes a separate `_verified.json`. Use a
new run ID for each retry. This local run needs 2025 data and model weights.
`--no-llm` and the empty API key prevent paid model calls. It is a local data
run, not part of the PR gate.

## RAG retrieval evaluation

The shared `f1-eval rag` command evaluates the production BGE-M3 retriever over
the 30 manually verified queries in
[`data/rag_eval/queries_v2.json`](https://github.com/VforVitorio/F1-StratLab/blob/dev/data/rag_eval/queries_v2.json):

```bash
uv run f1-eval rag
```

It reports conventional P@1/P@3/P@5, hit@5 for comparison with the historical
N30B notebook, MRR, retrieval-level citation match, wrong-year rate, and P50/P95
latency. The command runs the season-scoped production path and an unscoped
control. It loads BGE-M3 once and makes no LLM calls. The Markdown and JSON
reports land in `documents/eval_reports/rag.{md,json}`. The complete run needs
the local FIA PDFs and Qdrant index, so it stays outside the fast CI gate.

Issue #323 adds five verified 2026 questions and a separate A/B command. It
compares the production article-aware 512/64 index with a temporary 1024/128
candidate using the same BGE-M3 encoder and never mutates `data/rag/`:

```bash
uv run python scripts/benchmark_rag_chunking.py
```

The candidate is adopted only when P@5, MRR, citation match, and wrong-year
safety do not regress and at least one quality metric improves.

The fast gate took **56.24 seconds** on the development machine used for the
2026-09-16 audit. The complete suite took **245.64 seconds** with four workers,
down from **276.82 seconds** before this cleanup and **383.27 seconds** before
the tier split. The earlier serial comparison fell from **670.47 seconds** to
**525.48 seconds**. These figures are local wall-clock
measurements, so they are not a promise about every runner. On GitHub, the PR
test job fell from **127 seconds** to **100 seconds**. The previous feature push
also ran a duplicate **194-second** test job; feature branches no longer trigger
that push workflow, reducing the two-run cost from **321** to **100
job-seconds**, a **68.8%** reduction.

## Markers

Markers are declared in `pyproject.toml`. They explain why a test is excluded,
not whether the test is less important.

| Marker | Meaning | Default gate |
|---|---|---|
| `unit` | Pure hermetic logic | Included |
| `contract` | API, schema, serialization, or fixture boundary | Included |
| `data` | HF dataset, model weights, or measured tables | Excluded from the fast gate; optional manual data-tier run |
| `gpu` | CUDA-dependent execution | Excluded |
| `llm` | Live or hermetic LLM backend | Excluded until a stubbed tier exists |
| `slow` | Expensive measurement or real-path check | Excluded |
| `network` | Public service or external artefact | Excluded |

Pytest's `-ra` setting prints skipped tests. A skipped data test means that its
artefacts were not present and that measurement did not run.

## CI and scheduled checks

The `test` job in `.github/workflows/ci.yml` requires both `test_matrix` and
`cpu_install` to succeed. They run in parallel on backend and documentation
contract changes. Unrelated Markdown and OpenSpec-only changes skip the
expensive steps.

Pull requests to `dev` and `main` use Python 3.12. Pushes to `main` test
Python 3.11 and 3.12. The fast suite uses four xdist workers with
`--dist=loadfile` and coverage. Each interpreter must collect at least
2,358 cases and execute at least 2,071, based on the 2,482 selected and
2,180 executed at `9e60525d`. The independent CPU check installs the Git
revision and exercises both CLI entry points on Python 3.12.

The scheduled nightly does not download the model assets, so those
probes skip there. The optional manual nightly data-tier run downloads the
assets, executes the probes, then runs the real Melbourne CLI smoke.

To check onboarding after a packaging or data change, run
`gh workflow run nightly-tests.yml --ref main -f clean_install=true`.
This manual run replaces the full suite with an isolated Linux tool install.
It checks that the doctor detects missing data, runs Melbourne laps 5 to 7
without an LLM, then repeats the check and simulation with networking disabled.
Both simulations must report three successful laps and three decisions.

The excluded checks remain explicit:

- `nightly-tests.yml` runs the complete collected parent suite with coverage,
  Monday to Friday at 03:00 UTC and on demand.
- `network-contracts.yml` checks the published Hugging Face cards every Monday
  at 03:30 UTC and on demand.
- Data-backed evaluation runs locally on a machine with the HF dataset and
  model artefacts. Those files are intentionally not committed to the repo.

## What the efficiency pass changed

- MC-table regeneration now writes into pytest's temporary directory through
  `--json-out` and `--eval-dir`, so tests do not mutate committed artefacts.
- Raw-data and model-recompute measurements are marked `slow`.
- The registry tests call the specific metric they protect and use a cheap
  aggregator-wiring test for the join itself.
- The RAG-index script lazily imports PDF, Qdrant, and embedding dependencies,
  keeping import smoke tests lightweight.
- Six low-signal test cases were removed, plus one tautological assertion. No
  whole test module was removed.
- The parent repository carries a deterministic `mini_race.parquet` fixture;
  the telemetry submodule carries the FakeOpenAI server and recorded SSE
  fixtures. The hermetic run recorded during that pass had 107 passed, 4 skipped
  and no warnings.
- Interactive voice I/O is retired from the active tree. Team-radio audio and
  Whisper transcription remain active because they feed N29; the former voice
  implementation is preserved on the submodule's [`legacy_version` branch](https://github.com/VforVitorio/F1_Telemetry_Manager/tree/legacy_version).

## Dependency cleanup

The parent lock updates `accelerate` to 1.15.0 and `pytorch-lightning` to 2.6.6,
uses Torch 2.13.0 with CUDA 13.0 on Windows and CPU wheels elsewhere, and removes
unused `passlib` and `bcrypt`. Test environments use `httpx2` for Starlette's
current `TestClient`. The current lock uses Filelock 4.3.0, SoupSieve 4.1.3, Tornado 6.6.1, and
setuptools 84.2.1 address their locked dependency advisories. The project
metadata carries the SoupSieve floor for wheel installs and the Tornado floor in
the optional `dev` extra. Wheel `v2.7.6` was the first release to enforce those
bounds; the `v2.7.5` wheel does not carry them.
Pillow 13.0.0 removes all 60 Pillow entries from `osv-scanner.toml`. Arcade
3.3.3 still declares `pillow~=11.3.0`, so `uv` tool and wheel installs use
`uv-overrides.txt`; plain `pip` cannot apply the override. The application and
replay passed with Pillow 13. `uv pip check` still reports Arcade's declared
bound and the pre-existing Experta/frozendict mismatch.
PyArrow stays below 26 while NumPy remains below 2.0. PyArrow 25.0.0 is excluded
for an AArch64 SVE Parquet bug fixed in [25.0.1](https://arrow.apache.org/release/25.0.1.html).

When a production contract changes, update the matching guide under
`documents/dev_docs/` and this page in the same pull request. When deleting a
test, state which remaining assertion protects the behaviour and why the old
case was redundant.

Treat `src/agents/` as a protected path. Do not edit it for routine cleanup or
simplification. A feature change may touch it only after its impact is mapped,
the scope is minimal, and extra regression checks cover the affected contract.

## Further reading

- [pytest markers](https://docs.pytest.org/en/stable/example/markers.html)
- [pytest-xdist](https://pytest-xdist.readthedocs.io/en/stable/)
- [Coverage.py](https://coverage.readthedocs.io/en/latest/)
