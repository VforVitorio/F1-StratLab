# Proposal

## Why

The automatic labeler and PR-template validation workflows repeatedly fail before creating a job, while template validation succeeds when dispatched manually. The owner asked to remove those noisy automations and keep the repository's normal CI checks and human-facing PR templates.

## What Changes

- **BREAKING** Remove automatic path-based PR labeling and its unused mapping and tests. GitHub labels remain available for manual use, and Dependabot's own labels remain unchanged.
- **BREAKING** Remove the automatic PR-template status workflow, its callers in auto-update and Release Please, and the status-publishing mode in its helper.
- Remove the PR-template context from branch-protection preflight while retaining the `test`, `lint`, and `typecheck` contexts.
- Remove the weather-panel no-raise test whose five inputs and production call are already covered by the stronger `N/A` rendering test.
- Update repository guidance to explain that PR description templates remain available but no automated template status is published.
- Retain the template-policy helper as a read-only manual validator and keep its parser tests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This retires repository-only CI automation and changes contributor guidance; it does not change product behavior or a product-level OpenSpec capability. The change declares `skip_specs: true`.

## Impact

Affected files include `.github/workflows/labeler.yml`, `.github/labeler.yml`, `.github/workflows/pr-template.yml`, `.github/workflows/auto-update-prs.yml`, `.github/workflows/release-please.yml`, `scripts/pr_template_policy.py`, `scripts/setup-github.sh`, related infrastructure tests, `AGENTS.md`, `CONTRIBUTING.md`, and `docs/pages/ci-cd.md`. Pull request Markdown templates, existing GitHub labels, Dependabot label configuration, the read-only manual validator, and the three normal CI contexts remain available.
