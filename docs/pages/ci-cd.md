# CI/CD pipeline

Single source of truth for how F1 StratLab is built, tested, released and deployed. Reading it once explains how a commit becomes a published release and the live docs site.

The pipeline is split across ten GitHub Actions workflows, a release-please bot for versioning, Dependabot for dependency hygiene, and a few repository-level toggles that make everything work. The pull-request gate is deliberately small and fast; the scheduled workflows carry the expensive and external checks.

## Branching strategy

Three long-lived branches, in increasing order of stability. Every change branches off (`feat/…`, `fix/…`, `docs/…`) and opens a **pull request directly against `dev`**: `test` is a personal, day-to-day branch that is not part of the enforced PR chain (no PRs are opened against it in practice; `git log` shows feature branches merging straight into `dev`). `dev` is periodically promoted to `main` via its own PR, and `main` is release-only.

```mermaid
graph TD
    A[feature branch: feat/ fix/ docs/] -->|PR| D[dev]
    D -->|PR| M[main]
    H[chore/* or fix/* hotfix] -->|PR| M
    M -->|push trigger| RP[release-please branch]
    RP -->|merge release PR| M
    M -->|docs.yml deploy| GP[gh-pages]
```

| Branch | Purpose | Who pushes |
|---|---|---|
| `main` | Production / release branch | Merge commits from PRs only (from `dev`, or a hotfix branch) |
| `dev` | Integration branch | Merge commits from `feat/`/`fix/`/`docs/` PRs |
| `test` | Personal day-to-day branch | Direct commits; not part of the automated PR promotion chain |
| `legacy_version` | Historical snapshot | Nobody. Frozen |
| `gh-pages` | Published output of the `docs.yml` React SPA deploy | The `docs.yml` workflow |
| `release-please--...` | Auto-managed by the release-please bot | The release-please GitHub Action |

The default flow is `feature branch → dev → main`. Hotfixes go via a `chore/...` or `fix/...` branch straight to `main`. See [CONTRIBUTING.md](https://github.com/VforVitorio/F1-StratLab/blob/main/CONTRIBUTING.md) for the canonical statement of this rule.

## CI workflows

Nine workflows live under `.github/workflows/`. They run independently, on different triggers, and have different blast radii. The three below do the heavy lifting; the rest are listed after them.

| Workflow | What it is for |
|---|---|
| `ci.yml` | test / lint / typecheck / pip-audit, plus the PITWALL UI job |
| `release-please.yml` | version bumps, the CHANGELOG and the release PR |
| `docs.yml` | builds and publishes this site |
| `nightly-tests.yml` | full pytest suite, four workers and coverage, plus optional manual data-tier setup |
| `network-contracts.yml` | scheduled external Hugging Face publication contract |
| `codeql.yml` | SAST over the project's own code |
| `osv-scanner.yml` | cross-ecosystem vulnerability scan |
| `gitleaks.yml` | secret scanning over the repo and its diffs |
| `auto-update-prs.yml` | rebases low-touch PRs when `dev` moves |

GitHub still inserts the branch-specific Markdown PR templates. Area labels are applied manually, except for labels configured directly in Dependabot. There is no automated PR-body status check.

### `.github/workflows/ci.yml`

The workflow runs on pushes to `main` and on pull requests targeting `main` or `dev`.

- `test` publishes the branch result only when the Python matrix and the independent CPU installation both succeed.
- `test_matrix` runs pytest with coverage on Python 3.12 for pull requests and on Python 3.11 and 3.12 for pushes to `main`. Its logs show the 40 slowest phases and skips by area. Each active run must collect at least 2,358 cases and execute at least 2,071. These floors retain 95% of the counts at `9e60525d`.
- `cpu_install` installs the proposed Git revision on Python 3.12 in parallel with pytest. It checks both CLI entry points, the installed packages and real CPU operations.
- `lint` always runs Ruff checks and formatting, without syncing the ML/torch dependencies.
- `typecheck` runs `mypy src/rag/` when Python files or stubs under `src/` or `scripts/`, dependency configuration, or the workflow change. Markdown and UI-only changes skip this job.
- `pitwall-ui` builds the UI and checks the pages and assets before running AGENTS and DATA concurrently. Both browser processes must succeed for the smoke step to pass. The UI job remains advisory.
- `pip-audit` exports the locked Python dependencies and checks them with the pinned tool. The job is advisory while baselining.

The Python matrix and CPU installation share one path filter. Documentation inputs such as `README.md`, `INSTALL.md`, `docs/`, evaluation reports and diagrams keep their checks. Changes confined to OpenSpec proposals or unrelated Markdown skip both expensive steps. Pushes use full checkout history for the file comparison.

### Test tiers

The parent pytest configuration registers seven explicit markers:

| Marker | Meaning | Default PR gate |
|---|---|---|
| `unit` | pure hermetic logic | included |
| `contract` | API, schema, or fixture-backed protocol | included |
| `data` | HF dataset or model artefacts | excluded from the fast gate; optional manual data-tier run |
| `gpu` | CUDA-dependent work | excluded, local hardware |
| `llm` | live or stubbed LLM backend | excluded until a hermetic stub exists |
| `slow` | expensive measurement or real-path test | excluded, nightly or focused |
| `network` | external service or public artefact | excluded, scheduled workflow |

Run the fast gate locally with:

```bash
uv run pytest -n 4 --dist=loadfile -m "not data and not slow and not network" --cov=src
```

Run the complete local suite when changing test boundaries or preparing a
release:

```bash
uv run pytest -n 4 --dist=loadfile --cov=src
```

The `-ra` pytest setting keeps skipped and deselected tests visible. A skipped
data test means that the required artefact is absent; it is not a passing
measurement.

### Scheduled test workflows

`nightly-tests.yml` runs the full parent suite from a recursive checkout with
four xdist workers and coverage, Monday to Friday at 03:00 UTC or on demand.
Scheduled runs do not download the model assets, so model-dependent tests skip.
The optional manual data-tier run prepares the assets, runs the import-cost
probes, and then performs the real Melbourne CLI smoke.
`network-contracts.yml` runs the Hugging Face publication contract every
Monday at 03:30 UTC or on demand. Keeping these checks outside the PR gate
shortens reviews without deleting the evidence-producing tests.

### `src/telemetry/.github/workflows/ci.yml`

The telemetry submodule has its own CI in the `F1_Telemetry_Manager` repository.
It uses `astral-sh/setup-uv@v7` with Python 3.11, pins uv to `0.9.13`, and
caches the submodule `uv.lock`. The lint and unit-test jobs install only the
lightweight `ci` dependency group with `uv sync --frozen --only-group ci --no-install-project`.
The `api-boundaries` job installs the locked runtime, checks out the parent
repository at a pinned `main` commit, then runs route-scoping, payload, and
security tests with a zero-skip assertion. The parent CI checks the gitlink but
does not replace this workflow. The CI and webapp workflows push on `main` and
run on pull requests targeting `main`, `dev`, `testVictor`, or `testSanti`.
Code-scanning workflows also scan pushes and pull requests to those branches.

### `.github/workflows/release-please.yml`

Triggered on push to `main` and by manual dispatch with an existing release tag. Four jobs:

1. **release-please**, runs `googleapis/release-please-action@v5` with the built-in `GITHUB_TOKEN` (not a PAT: `main` carries no required status checks on the release PR, so a PAT buys nothing here). Reads commits since the last tag and, if any commit uses a bumpable prefix (`feat:`, `fix:`, `feat!:`), opens or updates a `chore(main): release X.Y.Z` PR on the bot branch. When that PR is merged, the same job creates the tag and the GitHub Release.
2. **publish-wheel**, gated by `if: needs.release-please.outputs.release_created == 'true'`. Checks out with `submodules: recursive` (so `src/telemetry`, the FastAPI backend, is baked into the wheel, which a prior release shipped without), runs `uv build` to produce a wheel and an sdist, then **smoke-tests the wheel** before uploading: installs it with `--no-deps` into a scratch venv and asserts all five console scripts (`f1-strat`, `f1-sim`, `f1-arcade`, `f1-webapp`, `f1-eval`) resolve and their backing modules shipped. Only then does `gh release upload` attach the wheel and sdist.
3. **prepare-release-lock** verifies the current Release Please PR and rebuilds `uv.lock` for the bumped package version.
4. **publish-release-lock** rechecks the PR identity and head before pushing the regenerated lockfile. There is no PR-template validation dispatch job.

```yaml
jobs:
  release-please:
    outputs:
      release_created: ${{ steps.release.outputs.release_created }}
      tag_name: ${{ steps.release.outputs.tag_name }}
      prs_created: ${{ steps.release.outputs.prs_created }}
      pr: ${{ steps.release.outputs.pr }}
  publish-wheel:
    needs: release-please
    if: ${{ needs.release-please.outputs.release_created == 'true' }}
  prepare-release-lock:
    needs: release-please
    if: ${{ needs.release-please.result == 'success' }}
  publish-release-lock:
    needs: prepare-release-lock
    if: ${{ needs.prepare-release-lock.outputs.has_pr == 'true' }}
```

### `.github/workflows/docs.yml`

Triggered on push to `main` only when one of the following paths changes: `docs/**`, `scripts/prerender_docs.mjs`, or the workflow file itself.

A single job stages `docs/` into `_site/`, installs `marked` via `npm install`, then runs `node scripts/prerender_docs.mjs docs _site` to render each `docs/pages/*.md` into a crawlable `/<slug>/index.html` and generate `sitemap.xml`, `llms-full.txt`, and `404.html`. After injecting the release version from `pyproject.toml` (replacing the `__DOCS_VERSION__` placeholder), it publishes `_site` to the `gh-pages` branch via `peaceiris/actions-gh-pages@v4`.

Concurrency is scoped to `docs-${{ github.ref }}` with `cancel-in-progress: true`, so two consecutive pushes to `main` will not stack two deploys.

See [docs maintenance](#/docs-maintenance) for the site-specific details.

## The release-please pipeline

A release goes through ten steps from the first commit to the published wheel.

```mermaid
sequenceDiagram
    participant Dev as Developer
    participant Repo as main branch
    participant Bot as release-please
    participant Rel as GitHub Release
    participant Art as Wheel + sdist

    Dev->>Repo: push commits (feat / fix)
    Repo->>Bot: push trigger on main
    Bot->>Bot: read commits since last tag
    Bot->>Repo: open/update chore(main): release X.Y.Z PR
    Bot->>Repo: prepare-release-lock: generate a version-matched lockfile
    Bot->>Repo: publish-release-lock: push the verified lockfile to the release PR
    Dev->>Repo: review and merge release PR
    Repo->>Bot: push trigger on main (again)
    Bot->>Rel: create tag vX.Y.Z + GitHub Release
    Art->>Art: uv build -> dist/*.whl + dist/*.tar.gz, then smoke-test the wheel
    Art->>Rel: gh release upload vX.Y.Z dist/*
    Rel-->>Dev: release page with artefacts attached
```

End users can install the release wheel with `uv`, using the compatibility
override shipped in the source checkout:

```bash
git clone --recurse-submodules https://github.com/VforVitorio/F1-StratLab.git
cd F1-StratLab
uv tool install --overrides uv-overrides.txt \
  https://github.com/VforVitorio/F1-StratLab/releases/download/vX.Y.Z/f1_strat_manager-X.Y.Z-py3-none-any.whl
```

Release cadence is event-driven, not calendar-driven. Releases happen whenever a bumpable commit lands on `main`.

## Dependabot policy

| Ecosystem | Cadence | Open PR cap | Ignored |
|---|---|---|---|
| `pip` | weekly, Monday 08:00 Europe/Madrid | 5 | `torch`, `torchvision` (any bump); `transformers`, `numpy`, `pandas`, `scikit-learn`, `lightgbm`, `xgboost` (major bumps only) |
| `github-actions` | monthly | 3 | none |

The ignore list exists for hard technical reasons:

- `torch` and `torchvision` are routed through CUDA-specific indexes (`[tool.uv.sources]`). Any automatic bump would invalidate the `cu130` Windows wheel route or the matched Torch/torchvision pair.
- `transformers` major bumps are blocked because the production model artefacts under `data/models/nlp/` are saved with tokeniser and config layouts that are not forward-compatible across major versions; bump only alongside re-training the affected notebooks (N17-N24).
- `numpy`, `pandas`, `scikit-learn`, `lightgbm`, `xgboost` block major bumps only (minor/patch flow through normally): their `2.x`/`3.x` releases have historically removed APIs the project relies on (e.g. `numpy` 2.0 dropped `np.bool_` aliases, `pandas` 3.0 removes several `DataFrame` methods). `tests/infra/test_dep_imports.py` exercises the relied-on surface so silent breakage is caught even on allowed bumps.

## Documentation deployment

The docs site at [docs.f1stratlab.com](https://docs.f1stratlab.com/) is a React SPA (plain `React.createElement`, no build step) served from the `docs/` directory and deployed to the `gh-pages` branch by `docs.yml`.

### The Pages source-mode trap

GitHub Pages can read its content either from a workflow artefact or from a branch. F1 StratLab uses the branch mode pointing at `gh-pages` because `peaceiris/actions-gh-pages` pushes to that branch directly. If a future docs deploy succeeds in CI but the live site shows stale content, check this setting first:

```bash
gh api -X PUT repos/VforVitorio/F1-StratLab/pages \
  -F build_type=legacy \
  -f 'source[branch]=gh-pages' \
  -f 'source[path]=/'
```

## Repository settings that make this work

- Allow GitHub Actions to create and approve pull requests. Required for release-please to open release PRs.
- Allow auto-merge on the repository. Required for `gh pr merge --auto` to be a valid option.
- GitHub Pages source = `gh-pages` branch. Required for the docs site to publish.
- A ruleset protects branch updates through pull requests. GitHub currently does not list required status-check contexts for `main` or `dev`; run `scripts/setup-github.sh` in preflight mode before enabling them.

The release-please job runs on the built-in `GITHUB_TOKEN`, not a repository-secret PAT. An earlier setup used a `RELEASE_PLEASE_TOKEN` fine-grained PAT, but `main` carries no required status checks on the release PR, so the PAT bought nothing and an expired one silently broke the job (a stale-but-truthy secret does not fall back to `GITHUB_TOKEN`). If a future deploy needs the release PR itself to trigger CI checks, reintroducing a PAT is the fix; until then, none is configured.

## Contributor checklist

Before opening a PR, run the same commands CI runs:

```bash
uv run pytest -v -n 4 --dist=loadfile -m "not data and not slow and not network" --cov=src
uv run ruff check . && uv run ruff format --check .
uv run mypy src/rag/
```

The local commands use `uv run`, so ruff comes from `uv.lock` and cannot disagree with the gate: the lock and `RUFF_VERSION` hold the same version, and a bump changes `pyproject.toml`, `uv.lock` and the workflow in one PR. CI itself uses `uvx ruff@$RUFF_VERSION` instead, because the `lint` job never syncs and would otherwise install the whole ML stack to check style.

Once the PR is open and green, target `dev` (see "Branching strategy" above: `main` is release-only) and queue it for auto-merge:

```bash
gh pr create --base dev --title "feat(arcade): live telemetry chart" --body "..."
gh pr merge <num> --auto --merge --body ""
```

The repo does not squash merges (release-please relies on individual commit messages), so use `--merge`, not `--squash`. Pass `--body ""`: `gh pr merge --merge` otherwise puts the PR title into the merge commit's body, and release-please parses that body too, a Conventional-Commit PR title there duplicates the CHANGELOG entry the branch commit already produced (hit in production on release 1.10.5).

## Failure modes and recovery

| Symptom | Likely cause | Command to fix |
|---|---|---|
| release-please PR not opened after `feat:` merge | Workflow permissions too low | `gh api -X PUT repos/.../actions/permissions/workflow -F default_workflow_permissions=write` |
| Wheel not attached to a freshly cut release | `publish-wheel` did not run | `gh workflow run release-please.yml --ref main` |
| Docs CI green but site shows stale content | Pages source set to `workflow` instead of `gh-pages` | `gh api -X PUT repos/.../pages -F build_type=legacy -f 'source[branch]=gh-pages'` |
| Dependabot bumped `torch` and broke CUDA wheel routing | Ignore rule missing from `dependabot.yml` | Close the PR and re-add the ignore entry |
| Need to roll back a bad release | Delete the tag and the Release | `gh release delete vX.Y.Z --yes --cleanup-tag` |
