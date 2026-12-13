# Design

## Context

The parent repository has separate GitHub Actions workflows for automatic path labeling and PR-template status publication. `auto-update-prs.yml` and `release-please.yml` dispatch template validation. `scripts/setup-github.sh` includes that status in the branch-protection preflight. The Telemetry submodule is a separate repository and is outside this change.

## Goals / Non-Goals

**Goals:**

- Remove the two user-requested automatic workflows and all active callers of them.
- Remove only the one test proven redundant by an identical input matrix and a stronger assertion on the same production function.
- Keep the human-facing PR templates, existing GitHub labels, Dependabot labels, and a read-only local template-policy command.
- Keep setup-github preflight aligned with the CI contexts that remain.
- Update contributor and CI documentation so it no longer claims these automations run or publish required statuses.

**Non-Goals:**

- Remove GitHub labels, change issue templates, or change PR template text.
- Remove Dependabot's explicit labels or its branch update workflow.
- Change the existing `test`, `lint`, and `typecheck` checks or branch rules beyond dropping the retired template context from the setup helper.
- Change Telemetry Manager workflows.

## Decisions

1. **Delete the labeler workflow, its YAML mapping, and the mapping-specific test.** The mapping has no consumer after the workflow is removed. Keep label definitions and Dependabot's own label configuration.
2. **Delete the PR-template status workflow and its two dispatch paths.** Remove the dispatch-only job from Release Please and the dispatch code and `actions: write` permission from `auto-update-prs`. Preserve Dependabot branch updates.
3. **Retain only read-only template validation.** Keep `--check-pr-number` and local body parsing, but remove event-driven status publication and its tests.
4. **Simplify the setup preflight to the CI contexts that still exist.** Keep base/head/SHA freshness checks for `test`, `lint`, and `typecheck`; drop the template-status lookup and required context. When explicitly run before changing branch protection, the helper may still validate open PR bodies locally through the read-only command; it never publishes a status.
5. **Keep the Markdown PR templates.** Update `AGENTS.md`, `CONTRIBUTING.md`, and `docs/pages/ci-cd.md` to say that templates are provided for drafting, labels are applied manually except where Dependabot assigns them, and no automated template status is published.
6. **Keep the weather output contract.** Remove only the separate crash-only cases because the same five inputs already flow through the rendering assertion, which fails both on an exception and on missing `N/A`. Do not infer wider permission to prune other tests from this duplicate.

## Risks / Trade-offs

- [Risk] PRs may arrive without area labels or complete descriptions. → Keep the existing labels and Markdown templates, and document that the author or maintainer applies labels and checks the description.
- [Risk] A stale reference could leave a workflow dispatch failing or make setup-github reject every PR. → Search all tracked callers and update the setup helper and its contract tests with the workflow deletions.
- [Risk] The standalone policy helper may be mistaken for an enforced gate. → Keep it read-only, document that it is manual-only, and remove it from branch-protection status checks.

## Migration Plan

1. Remove the two workflows and the labeler-only configuration/test.
2. Remove dispatch callers and obsolete permissions.
3. Align setup-github checks, repository guidance, CI documentation, and workflow tests.
4. Validate OpenSpec, inspect the diff, and search for active references to the removed workflows. Do not run CI or tests as part of this audit turn.

Rollback restores the deleted workflows and callers together with their matching configuration and guidance; the Markdown templates and label catalog remain available.
