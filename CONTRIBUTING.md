# Contributing

Short guide for anyone cloning the TFG to experiment, fix a bug, or
propose a change.

## Contributions are paused until v3.0.0

**This is temporary, and it is about timing rather than about the work.**

The repository is in the middle of heavy development: surfaces are being
migrated (the PySide6 dashboard was retired in favour of PITWALL), the data
plane is being rewired, and the sprints run against a sequenced plan where each
one depends on the shape the previous one left. An incoming pull request, however
good, lands in the middle of that and reorders it.

Therefore, **external contributions are not being accepted for now**. Issues are welcome and
useful. Project-maintained work continues through reviewed pull requests to `dev` and
promotions from `dev` to `main`.

**Once v3.0.0 is operational, contributions open up.** That is the milestone
where live inference lands and the architecture stops moving underneath
everything else; after it, this section goes away.

## Building a release wheel

**`npm run build` first, then `uv build`.** The release workflow syncs the
locked dependencies, installs the wheel over the source package, and checks
both PITWALL pages and their assets through the installed server.

PITWALL's two windows ARE the Vite bundle. `src/pitwall/ui/dist/` is gitignored
build output, so a clean checkout does not have it, and a wheel built in that
state installs an `f1-pitwall` that starts, finds no bundle, prints its build
hint and exits 1. Measured on 2.5.1: the wheel carried three build-tool JSONs
from the UI folder and **zero** files of the bundle.

```bash
cd src/pitwall/ui && npm ci && npm run build && cd -
rm -rf build                     # setuptools reuses build/lib and will re-copy stale files
uv build --wheel --python 3.11.5
```

Then install the wheel into the full locked environment. Run the server from
outside the repo so imports resolve to the installed wheel:

```bash
uv sync --all-extras --frozen
uv pip install --python .venv/bin/python --no-deps --force-reinstall dist/*.whl
cd /tmp && F1_STRAT_DATA_ROOT=/path/to/F1_Strat_Manager/data /path/to/F1_Strat_Manager/.venv/bin/f1-pitwall
```

Both windows must open and render real data. `pip install` without an error is
not the check.

## Branching model

Three long-lived branches, in increasing order of stability:

| Branch | Meaning |
|---|---|
| `test` | Personal sandbox for experiments and local validation. |
| `dev`  | Integration branch for reviewed short-lived work and promotion target. |
| `main` | Ultra-stable, release-only, release-please tags from here. |

**For a change, branch from `dev` (`feat/…`, `fix/…`, `docs/…`) and open a pull
request against `dev`.** Promotion flows `short-lived branch → dev → main`.
Promote reviewed `dev` through a separate pull request to `main`. Do not merge
short-lived branches directly into `main`. Delete a source branch after merge.

## Pull request templates

The default `.github/pull_request_template.md` is for short-lived branches targeting
`dev`. For a `dev` to `main` promotion, select
`.github/PULL_REQUEST_TEMPLATE/promotion.md` with GitHub's `template` query parameter.
The promotion form opens directly at
[the `dev` to `main` comparison](https://github.com/VforVitorio/F1-StratLab/compare/main...dev?quick_pull=1&template=.github%2FPULL_REQUEST_TEMPLATE%2Fpromotion.md).
The `pr-template-dev` or `pr-template-main` status validates the body against its
target branch. Normal CI supplies test, lint, and typecheck results under
`test-dev`/`lint-dev`/`typecheck-dev` or `test-main`/`lint-main`/`typecheck-main`.
The setup script will configure these contexts as required only after it verifies
current successful runs on both bases. Dependabot and Release Please use narrowly
scoped exceptions for template prose only. GitHub may require an owner to approve
workflows triggered by a `GITHUB_TOKEN`-created or updated PR.

A PR that first adds the base-only template workflow cannot run it from a base
branch that does not contain that workflow yet. Do not create a substitute status
or claim enforcement is active. Require the available normal CI checks, document
the bootstrap limitation, then enable template requirements only after both base
branches report current successful contexts.

Only `.github/workflows/pr-template.yml` publishes the template status. The
auto-update and Release Please workflows request a validation run through
`workflow_dispatch`; they do not publish statuses themselves. Auto-update may
update same-repository Dependabot PRs with the expected labels, but it never
updates a human-authored branch.

Template content is checked after rendering it with GitHub's GFM endpoint, so
empty links, reference definitions, HTML comments, and code examples do not
count as visible section content.

Run `scripts/setup-github.sh` in preflight mode before changing branch protection.
It requires recent successful base-specific checks for every open same-repository PR
to both branches. Pass `--apply` only after reviewing the preflight; existing protection
settings are preserved. Until those checks exist on both branches and the script is
applied, treat template enforcement as prepared but not active.

After editing a PR body, wait for the newest template-policy run to finish before
merging. GitHub schedules body validation asynchronously, so the prior commit status
can remain visible briefly. Closing a PR also reruns validation for any open PR that
shares its head commit. If a sibling changes its head and your shared status stays red,
make the required body edit on your PR and wait for its new check.

The development template records the change, related issue, OpenSpec applicability,
real-path verification, and known risks. The promotion template records included PRs,
issue outcomes, verification on the integrated result, release follow-up, and remaining
limitations. An issue may close only after the change reaches `main` with required CI
green or after an evidence-backed `not planned` decision.

## OpenSpec

OpenSpec uses the `spec-driven` schema. Write artifacts in English. Use an OpenSpec
change for behavior, security, public or data contracts, migrations, and changes that
span multiple surfaces. Record why a spec does not apply to a routine dependency bump,
documentation-only change, or tracker-only cleanup. An implementation agent must use
the approved change and stop if implementation reveals a behavior decision that is not
in the spec.

Before starting the Rival Agent TFM, clear the open core bug, security, correctness,
and audit work. Close a finding only with main-branch verification or an evidence-backed
decision that the proposed code change is not planned. Keep deferred features and
ecosystem proposals in the roadmap rather than treating them as current maintenance.

## Development setup

```bash
git clone https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
git submodule update --init --recursive     # src/telemetry/ is a submodule
uv sync --all-extras                         # base deps + the dev extra (pytest, ruff, mypy)
cp .env.example .env                         # add OPENAI_API_KEY here
```

Run once to pre-populate the data cache on first launch:

```bash
python -c "from src.f1_strat_manager.data_cache import ensure_setup; ensure_setup(show_progress=True)"
```

Seven entry points after install (`pyproject.toml::[project.scripts]`):

| Command | What it runs |
|---|---|
| `f1-strat` | Interactive CLI wizard with parent preflight and a provider-bound simulation worker |
| `f1-sim` | Headless CLI via `scripts.f1_sim:main` with a Rich live panel |
| `f1-arcade --strategy` | 2D replay + the two PITWALL windows (AGENTS and DATA) |
| `f1-webapp` | Post-race web app (wraps `docker compose up`: FastAPI backend + React SPA) |
| `f1-eval` | Regenerates the model evaluation reports (`registry`, `calibration`, `hygiene`, `nlp`, `models`, `projection`, `alert-llm` subcommands) under `documents/eval_reports/` |
| `f1-pitwall` | Opens both PITWALL windows for an Arcade process that is already running |
| `f1-prefetch` | Prepares selected race rounds for replay; cached rounds are skipped unless `--force` is used |

The wizard dispatches through [`scripts/cli/worker.py`](scripts/cli/worker.py)
after the `f1-sim` preflight. The [simulation development guide](documents/dev_docs/simulation-guide.md#interactive-worker)
describes worker reuse and timing markers.

## Code style

- **Classes for stateful logic, pure functions for stateless helpers.**
  One responsibility per helper; if a function passes 50 lines or mixes
  concerns, split it.
- **English only** in source, docstrings, comments, and commit
  messages.
- **Prose docstrings** explaining WHY + WHAT and what each field
  enables for downstream code. No code examples inline.
- **No floating logic at module level**, only imports, setup,
  constants. Anything else belongs inside a function or class.
- **Type hints everywhere** on public function signatures; annotate
  variables only when the type is non-obvious.
- **Comments only when the WHY is non-obvious**, hidden constraints,
  subtle invariants, workarounds. Do not narrate what well-named code
  already says.

The conventions are enforced informally by review, not by a hard
linter pipeline. `ruff` and `mypy` are configured in `pyproject.toml`
with exclusions for `legacy/`, `notebooks/`, and the submodule paths;
they exist to catch regressions, not to style-police.

## What NOT to touch

Some code carries hard rules set by the TFG author:

- **`scripts/run_simulation_cli.py`**, the TFG's PMV (first working
  CLI). Duplicate before modifying; do not refactor in-place.
- **`src/agents/` internals**, stable contract for the CLI, the Arcade
  and the web app backend. Additive entry points are welcome (see
  `src/strategy/inference/engine.py::run_lap`, the shared per-lap pipeline
  call all three surfaces route through), but do not refactor existing
  agent modules in place.
- **`notebooks/**`** and **`legacy/**`**, exploration / historical
  archive, different conventions.

## Platform safeguards (Windows)

A few load-bearing patches live near the top of the CLI to keep
`f1-sim` / `f1-strat` usable on Windows hosts. **Do not remove them
without testing on Windows first**, they paper over real issues that
only surface there:

- **`threading.excepthook` filter** in
  [`scripts/run_simulation_cli.py`](scripts/run_simulation_cli.py).
  Whisper / torch / triton fall back to subprocess JIT or ffmpeg
  decoding paths whose stderr is **cp1252** on the Windows console
  host. Python's `subprocess._readerthread` decodes that as UTF-8 and
  crashes mid-byte (`UnicodeDecodeError: byte 0x82`). The parent loop
  is unaffected, but the traceback floods the Rich live panel. The
  hook swallows **only** `UnicodeDecodeError` whose stack passes
  through `_readerthread`; every other thread exception goes to the
  default hook unchanged.

- **`KeyboardInterrupt` wrapper** on the `main()` of both
  `run_simulation_cli.py` and `scripts/f1_cli.py`. Exits with status
  130 and prints a single italic *Interrupted.* line so Ctrl+C in a
  Rich Live render does not leak a stack trace through the panel
  borders.

- **`soundfile` decode path** in
  [`src/nlp/radio_runner.py`](src/nlp/radio_runner.py)
  `WhisperTranscriber.transcribe`. It avoids `librosa.load` because on
  Windows it can fall back to the `audioread` backend, which spawns
  ffmpeg with the same cp1252 / utf-8 reader-thread issue. Decoding
  the OpenF1 MP3 corpus through libsndfile + `librosa.resample`
  bypasses that fallback entirely.

Linux / WSL hosts emit UTF-8 from the same subprocesses, so none of
these safeguards trigger there. They are no-ops on POSIX.

## Pull request checklist

- [ ] Branch off `dev` (`main` is release-only).
- [ ] `uv run pytest -n 4 --dist=loadfile -m "not data and not slow and not network"`
      green. This is the fast local equivalent of the required CI gate.
- [ ] Run the complete local suite before a release or a change to test
      boundaries: `uv run pytest -n 4 --dist=loadfile`.
- [ ] If `tests/eval/` or another data-backed area changed, run its data tier
      locally. CI deliberately excludes model and dataset measurements from
      the PR gate; a skip in CI is not evidence that the measurement passed.
- [ ] If `src/telemetry/*` changed, commit inside the submodule and
      bump the submodule pointer in the parent repo.
- [ ] The relevant `documents/` guide or audit and the matching `docs/pages/`
      page are updated when behaviour, tests, or CI contracts change.
- [ ] One logical change per commit; imperative subject line; **no
      `Co-Authored-By` or AI-attribution trailers, ever.**
- [ ] If a new sub-agent output was added, update
      `docs/pages/agents-api.md`.

## CI pipeline

The pull-request gate runs the fast, hermetic part of the suite. Expensive
measurements and external contracts run in separate scheduled workflows so a
normal review gets a useful answer quickly without hiding the broader checks.
See [`documents/dev_docs/testing-guide.md`](documents/dev_docs/testing-guide.md)
for the full tier policy.

Five jobs are defined in the parent workflow (`.github/workflows/ci.yml`):

| Job | Installs | Runs |
|---|---|---|
| `lint` | nothing, ruff via `uvx ruff@$RUFF_VERSION` | `ruff check .` + `ruff format --check .` |
| `typecheck` | `uv sync --extra dev` (mypy ships in the dev extra) | `mypy src/rag/` |
| `test` | `uv sync --all-extras` (same set: `dev` is the only extra) | `pytest -v -n 4 --dist=loadfile -m "not data and not slow and not network" --cov=src` + collected-test-count floor |
| `pip-audit` | `uv export` to a requirements file | `pip-audit` against the locked deps (advisory, `continue-on-error: true` while baselining) |

`test` and `typecheck` are additionally gated by `dorny/paths-filter`:
they run when source, tests, scripts, data contracts, documentation, or CI
configuration changes. A purely unrelated change can still skip their real
work while reporting green. The fast test expression excludes `data`, `slow`,
and `network` tests; `-ra` keeps the skip summary visible. `lint` and
`pip-audit` stay always-on.

The scheduled workflows complete the excluded surface:

- `.github/workflows/nightly-tests.yml` runs the full suite with four workers
  and coverage from a recursive checkout.
- `.github/workflows/network-contracts.yml` runs the Hugging Face publication
  contract every Monday and on demand.

The nightly suite is an observability check, not permission to weaken a
failure. A data-backed failure still needs local reproduction and an explicit
decision before a release.

All jobs share uv's wheel cache (`enable-cache: true`, keyed off
`uv.lock`), so the cache only invalidates when the resolved graph
actually changes, cosmetic edits to `pyproject.toml` (re-ordering,
tool config, comments) reuse the wheel store. Sync calls use
`--frozen` to skip resolution and install the locked versions
directly. The `typecheck` job additionally caches `.mypy_cache/` so
incremental runs only re-check files whose hash has changed.

**On `uv.lock`:** the lockfile IS committed. Bumping a dependency
manually means running `uv lock` locally (or letting `uv add` /
Dependabot do it automatically) and committing the updated lockfile
alongside the `pyproject.toml` change. CI runs `uv sync --frozen`,
which fails when the lockfile and pyproject disagree, that is the
intended early-warning when someone forgets to re-lock. Subsequent runs drop "Install dependencies" from ~60s to
<10s.

A `concurrency:` block at the top of the workflow cancels in-flight runs
when a newer commit lands on the same ref. This was added after
release-please's back-to-back PR refreshes piled 4+ runs into the queue
at once and stranded them for 20+ minutes.

### PR labels

Every pull request gets auto-tagged with one or more `area:` labels by
`.github/workflows/labeler.yml` (path-based via `actions/labeler@v6`).
Dependabot PRs additionally get their label set by `dependabot.yml` so
the tag is in place the moment the PR opens, no need to wait for the
labeler workflow to run.

| Label | Triggered by | Quick risk read |
|---|---|---|
| `area: codebase` | `src/`, `scripts/`, `notebooks/` | Default to careful review, touches product code |
| `area: deps` | `pyproject.toml`, `uv.lock`, pip Dependabot | Low-medium; `test_dep_imports.py` is the safety net |
| `area: ci-cd` | `.github/workflows/`, `.github/dependabot.yml`, `.github/labeler.yml`, GitHub Actions Dependabot | Low impact on product; max damage is breaking the pipeline |
| `area: docs` | `docs/`, root `.md` files | Merge and forget |
| `area: tests` | `tests/` | Low impact on shipping code; useful diff signal |

PRs that combine labels (e.g. `area: codebase` + `area: deps`) get more
attention than single-area PRs, since they couple a code change with a
dependency move. The labeler workflow re-evaluates on each push, so
labels stay in sync with the actual file diff over the life of the PR.

To add a new label, create it via `gh label create "area: <name>" --color <hex>`
first, then add a matching block to `.github/labeler.yml`. Labels do
not auto-create, the workflow silently skips entries pointing to
non-existent labels.

### Auto-update of dependency PRs

`.github/workflows/auto-update-prs.yml` watches every push to `main` and
`dev`. It updates only same-repository Dependabot PRs labelled `area: deps`
or `area: ci-cd`, unless `do-not-rebase` is set. It requests a fresh template
check for every open same-repository PR targeting the updated base. Combined
with the branch-protection setting
`required_status_checks.strict: true`, this removes the manual "Update
branch" click a stale Dependabot PR would otherwise need.

Human-authored PRs are never updated by this workflow. Add the `do-not-rebase`
label to a Dependabot PR the workflow should skip.

### Dependency-bump safety net

`.github/dependabot.yml` opens weekly PRs whenever an upstream library
publishes a release that does not fit the upper bound declared in
`pyproject.toml`. Two layers guard the project against silently
accepting a bump that breaks something:

1. **Major bumps blocked on core ML libs**: `numpy`, `pandas`,
   `scikit-learn`, `lightgbm`, `xgboost`. Dependabot will still propose
   minor and patch bumps; majors must be reviewed and applied manually.
2. **`tests/infra/test_dep_imports.py`** runs on every CI invocation (including
   Dependabot PRs). It is organised in three tiers:
   - **Tier 1**, exercises the actual API surface of the most critical
     dependencies (fit/predict on a tiny matrix, parquet round-trips,
     tokeniser encode/decode). Catches breaking changes that a plain
     `import` would not see.
   - **Tier 2**, parametrised plain-import smoke for every other
     declared dependency. Catches binary / DLL / wheel breakage at
     install time.
   - **Tier 3**, pins specific API shapes that have bitten the project
     before (`huggingface_hub.snapshot_download` kwargs, `langchain_core`
     import paths, `np.bool_` alias). Grows whenever a new upstream
     incident reveals a fragile call site.

### Security workflows

Three additional workflows run independently of `ci.yml`, all scoped to
the parent repo (the `src/telemetry` submodule has its own scanner
coverage, tracked separately):

- **CodeQL** (`.github/workflows/codeql.yml`): SAST on Python and the
  `docs/` React SPA, `security-extended` query suite, on push/PR to
  `main`/`dev` plus a weekly schedule.
- **gitleaks** (`.github/workflows/gitleaks.yml`), secret scanning over
  full history on push/PR plus a weekly schedule, complementing GitHub's
  native secret scanning.
- **OSV-Scanner** (`.github/workflows/osv-scanner.yml`), cross-ecosystem
  vulnerability scan against OSV.dev on `uv.lock`; blocking (any new,
  un-waived CVE fails the build). Known unfixable CVEs (Pillow, torch,
  ecdsa) are waived with documented reasons in `osv-scanner.toml`.

## Issue templates and labels

File an issue through the GitHub UI. Templates cover bug reports, data issues,
feature requests, audit findings, and epics. Bug and data forms ask for evidence
and a reproducible result. Feature and audit forms ask for observable acceptance
criteria. The data form uses the existing `area: data` label.

Use `bug`, `enhancement`, `security`, `performance`, and `documentation` to
describe work type. `audit` records that a finding came from an audit and can
overlap the work type. `area: …` labels describe the surface, and one `priority:`
label records urgency. `epic` is reserved for parent issues with native GitHub
sub-issues. Use GitHub's close reason for duplicate, invalid, or not-planned work
instead of adding a second status label.

Do not copy child checkboxes into epic descriptions. Link child issues through
GitHub's native sub-issue feature. Close or consolidate a source issue only after
its remaining acceptance criteria and dependencies are linked from the surviving
issue or public roadmap.

## Related reading

- [`README.md`](README.md), project overview.
- [`ARCHITECTURE.md`](ARCHITECTURE.md), one-page topology.
- [`INSTALL.md`](INSTALL.md), deep-dive install per surface.
- [`ROADMAP.md`](ROADMAP.md), release plan and completed phases.

## Commit message convention

This repository is now versioned automatically by
[release-please](https://github.com/googleapis/release-please). The bot
watches every push to `main`, reads the commit subjects, and opens a
`chore: release X.Y.Z` pull request whenever it detects bumpable commits.

Commit subjects must follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/):

| Prefix          | Effect on the next release           |
|-----------------|--------------------------------------|
| `feat:`         | minor bump (`X.Y.Z` -> `X.Y+1.0`)    |
| `fix:`          | patch bump (`X.Y.Z` -> `X.Y.Z+1`)    |
| `feat!:` / `fix!:` or a `BREAKING CHANGE:` body line | major bump (`X.Y.Z` -> `X+1.0.0`) |
| `chore:`, `ci:`, `docs:`, `refactor:`, `test:`, `style:`, `build:` | no bump, still listed under the right CHANGELOG section if not hidden |
| `bench:`, `eval:`, `perf:` | no bump, surfaced in the CHANGELOG under their own section |
| `lint:`         | no bump, hidden from the CHANGELOG    |

Scopes are optional but encouraged for clarity, e.g. `feat(orchestrator): ...`,
`fix(rag): ...`, `bench(whisper): ...`. Subjects should stay under 72
characters; body text is free-form and goes after a blank line.

Squash-merging on GitHub edits the squash commit subject, make sure
that subject still follows the convention, otherwise release-please
will miss the bump.

See [the release-please config](release-please-config.json) for the
exact section mapping used by this repo.
