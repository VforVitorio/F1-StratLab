# Design

## Context

The repository already has a short-branch-to-`dev` and `dev`-to-`main` flow, but its local GitHub setup script still describes direct integration through `test`. The repository has an active ruleset named for `main`, but live rule evaluation returned no effective rules for `main` or `dev`. The release and dependency update workflows use `GITHUB_TOKEN`, so their branch updates do not reliably trigger a second pull request workflow. See `proposal.md` for the motivation and the two capability specs for required behavior.

## Goals / Non-Goals

**Goals:**

- Make human PR content depend on its base branch and make the matching base-specific status required before merge.
- Let only verified Dependabot and Release Please PRs skip human prose while still publishing the template status.
- Keep the check independent of untrusted PR code.
- Keep OpenSpec artifacts in English and project-wide agent instructions in tracked files.
- Preserve all actionable acceptance criteria when issues are consolidated or moved out of the active queue.

**Non-Goals:**

- Implement the fixes, security remediations, audits, or Rival Agent feature tracked by the existing issues.
- Add a project board, new issue-status labels, hooks, or a new runtime dependency.
- Rewrite the ignored local `CLAUDE.md` or alter the local `src/telemetry` checkout.

## Decisions

### Select PR templates by the target branch

Use `.github/pull_request_template.md` as GitHub's default for short-lived branches targeting `dev`. Add `.github/PULL_REQUEST_TEMPLATE/promotion.md` for promotions to `main`, and link to it from the contributor guide with GitHub's `template` query parameter. A single validator chooses required sections from the live PR base branch, so using the wrong template fails even if the author followed a stale local instruction.

### Validate metadata from the base branch

Run the validator on `pull_request_target`, check out only the PR base SHA, and fetch current PR metadata through the GitHub API. Render each body with GitHub's GFM endpoint before checking visible level-two sections. Never check out or execute PR-head code in this workflow. The same trusted workflow also accepts `workflow_dispatch` requests from the base branch for bot-created or bot-updated PRs. It is the only publisher of `pr-template-dev` and `pr-template-main`. Runs sharing a base and head SHA use a non-cancelling concurrency group so one publisher cannot overwrite a newer result for a shared status. Each run sets the status to pending, then validates every open PR to the same base that shares that head SHA. Closing a sibling triggers another validation for the remaining PRs. When a sibling changes its head, the old group's status can remain red; the remaining author must edit the PR body to request a refresh. Body edits are asynchronous, so authors and reviewers must wait for the newest policy run before merging.

### Keep bot exceptions narrow and status-complete

Exempt only a same-repository Dependabot branch with the authenticated `dependabot[bot]` login and account ID `49699333` targeting an allowed base, or the exact Release Please branch with the authenticated `github-actions[bot]` account ID `41898282` targeting `main`. The exception skips the human body sections only. Auto-update changes only eligible Dependabot branches, then requests validation from the single trusted publisher. Release Please requests validation after lock preparation and publication. Neither workflow publishes template statuses or test, lint, and typecheck results. The repository's normal PR CI remains authoritative and GitHub may require an owner to approve workflows triggered by a `GITHUB_TOKEN`-created or updated PR.

### Configure branch rules only after the check exists

The setup script preflights every open same-repository PR and requires recent successful `test-dev`/`lint-dev`/`typecheck-dev` or `test-main`/`lint-main`/`typecheck-main` checks plus the matching template context before changing classic branch protection. Each CI check must resolve to the `CI` workflow and a `pull_request` run associated with an open PR sharing the current head SHA, base SHA, and repository. Status checks are commit-scoped, so sibling PRs with the same base and head share valid CI evidence. Current CI and template runs identify GitHub Actions app 15368. The setup requires recent evidence from those workflows and sends context-only checks so GitHub pins each context to its recent reporting app. Unmanaged existing contexts and explicit sources other than GitHub Actions stop setup for manual review; the script will not discard them. Signature protection remains untouched because GitHub configures it through a separate endpoint. The template status must be the latest successful status on that head, carry a fingerprint of all current open same-head PR bodies, and link to a completed run of the base-only template workflow. The workflow may be triggered by `pull_request_target` or a trusted `workflow_dispatch` on the matching base branch. It defaults to read-only preflight and requires `--apply` for changes. Preserve existing protection fields, fail closed if a protection cannot be read, require PRs and green checks for admins, disable force pushes on `dev` and `main`, and roll back both branches if either update fails. Do not edit the existing repository ruleset.

### Keep tracker types separate from provenance and area

Retain the existing `bug`, `enhancement`, `security`, `audit`, and `epic` labels as work classifications, area labels for changed domains, and priority labels for urgency. Move `perf` uses to `performance` before removing `perf`. Remove unused stock labels only after checking templates, workflows, scripts, all issue states, and PR history. Do not collapse `documentation` into `area: docs`, since one describes work type and the other touched area.

### Use GitHub's native parent links and preserve source issues

Link genuine epic children through native sub-issues and keep unrelated milestone items out of the parent. Correct stale epic bodies against live issue states. For a merged or deferred issue, update a surviving issue or public roadmap with the full accepted scope and retain a cross-link to the original issue before closing it. Do not mark an unresolved implementation issue completed merely because an evidence gate says NO-GO.

## Risks / Trade-offs

- [Bot updates may wait for workflow approval] → Keep standard PR CI authoritative; report GitHub's approval requirement and never replace its checks with locally published success statuses.
- [A base-only validator reads stale event content] → Fetch the current PR body, base, author, head repository, branch, and SHA through the API on every run.
- [A status can be reused across PRs or bases] → Name CI checks with the PR base, use separate `pr-template-dev` and `pr-template-main` contexts, and aggregate all open PR bodies sharing a base and head SHA before publishing the template status. Publish `pending` first, refresh when a same-head sibling closes, and serialize template runs per base and SHA. A sibling that moves to another head can leave the old group red; the remaining author must edit the body to request a refresh. A previous green can also remain briefly until GitHub starts the body-edit run, so reviewers wait for the newest run before merging.
- [The default Actions token can write from CI] → Set CI workflow permissions to read-only and prevent checkout credentials from persisting into PR test jobs.
- [Release lock maintenance needs a write] → Generate the lock in a read-only job after validating the exact Release Please author, then pass only the lockfile artifact to a separate trusted writer job that rechecks the PR head before pushing.
- [Bot verification could bless code it did not test] → Do not publish substitute CI statuses from the auto-update or Release Please jobs. Their PRs use the repository's ordinary CI checks.
- [Bulk issue closure hides remaining work] → Migrate acceptance criteria first, preserve source issue links, and verify every intended close reason before changing state.
- [The live branch rules differ from the script] → Treat the script as the desired configuration, verify rulesets and classic protections after the workflow is on both bases, then apply it.

## Migration Plan

1. Add templates, the metadata-only validator, issue forms, OpenSpec guidance, and the accurate GitHub setup script on the short-lived branch.
2. Verify templates and validator locally. Submit the first branch PR with the development template and promote it with the promotion template. The first PRs use the templates manually because the check is not active on their base branches yet.
3. After the workflow exists on `dev` and `main`, observe successful template statuses for both bases and successful normal CI on representative human, Dependabot, and Release Please PRs.
4. Configure branch-specific PR-template contexts on `dev` and `main` only after all required contexts have succeeded. Preserve existing protection settings.
5. Apply issue consolidations and label migrations in small batches. Verify parent-child links, milestone counts, labels, and open/closed state after each batch.

Rollback for a failed two-branch protection update is automatic: if the `main` PUT fails after `dev` succeeds, the script restores the captured `dev` settings. The script does not retain a backup after successful application; later branch-protection rollback is a manual GitHub settings operation. Revert template and workflow files through Git. Closed issues remain available and can be reopened; their content and history are retained.

## Issue Migration Matrix

The following migrations reduce duplicate and unscheduled tracker entries. A source issue is not closed until its unique acceptance criteria are present in the destination or public roadmap.

| Source | Destination | Treatment |
| --- | --- | --- |
| #179 E9 | #1407 | Keep the four completed child issues and close milestone #14. E9 belongs to the Telemetry React webapp, not PITWALL. Track it separately under the UI and telemetry milestone, then keep the epic closed. |
| #245 | #175 | Merge first-run resolver and preparation UX criteria. Close #245 as duplicate after updating #175. |
| #239 | #443 plus its own residual scope | #443 fixed the raw/featured defaults, but the interactive `f1-strat` year selector and H2H launch do not yet propagate the chosen season. Keep #239 open with that residual scope. |
| #1199 | #205 | Keep the circuit safety-rate defect as a distinct core model-correctness issue. Do not hide it in the deferred 2026-readiness epic. |
| #1206 | #205 | Keep the correctness issue open. The live pace-model path disagrees with training maps for 2023 and 2024; resolve the season-specific mapping and retrain if the intended mapping changes. |
| #246 | #294 and public roadmap | Keep release-time data/model revision pinning in #294. #246 is closed as not planned, with its complete migration scope retained in the issue body and its roadmap entry drafted locally for publication. |
| #557 | #208 | Link #557 as a native child. Keep it open for calibration, the real rival-pit consumer path, and the A/B evidence; #208 owns the broader decision evaluation. |
| #238, #248 | Public roadmap | Both are closed as not planned with their acceptance criteria retained in the issue bodies. Their local roadmap entries await publication. |
| #287, #295, #297, #1075 | Public roadmap | Preserve the PITWALL parity decision, desktop packaging, PyPI provenance, and radio-row motion. Keep these open until the matching roadmap entries are published, then retire only the work with no scheduled deliverable. |
| #307 | RadioGate and 2026 roadmap | Preserve the NER baseline of 0.4151, dead classes, and the Audi/Cadillac/Madring/Manual Override vocabulary boundary in a deferred model-refresh proposal. Keep #307 open until the public roadmap carries those criteria. |
| #648-#651 | Long-horizon roadmap | Preserve neutralisation evidence, precomputed contingencies, and traffic/rejoin research with their dependency order. Close the issue group as deferred and keep milestone #29 as an empty future shell. |
| #715 | #724 | Move the current no-call and coverage evidence into the evidence gate. Close #715 as duplicate only after the parent records the current measurements. Keep #724 open because the future-horizon tyre and continuation measurements remain outstanding. |
| #1201 | Main and deferred roadmap | The no-LLM wake gate and manual override shipped in #1242 and main promotion #1267. Close as not planned for the current release train because rich-mode gating still requires an unapproved paid measurement; retain that condition in the roadmap. |
| #282 | Standalone v2.8 Rival Agent milestone | Remove the stale body claim that #282 is a child of closed PITWALL Epic #281. Keep the runtime observation contract as a standalone TFM deliverable related to #242/#247. |
| #242 | #175, #294, and v2.8 Rival Agent milestone | Retitle and re-scope #242 as the Rival Agent feature-data epic, with #247 as its active native child. Move first-run scope to #175, release pinning to #294, and PitLab's future contract to the roadmap. Move #242 and #247 to v2.8. Close milestone #21 after its remaining active work has moved. |

Reopen #235 because its prior close shipped removal of the duplicate skeleton but left the accepted CLI runner decomposition undone. Keep it in the CLI milestone and state the protected-PMV boundary in its acceptance criteria.

Move #210, #242, #247, and #282 into the populated v2.8.0 Rival Agent milestone. Keep #286 as a later PITWALL feature because its overlay is not required for the initial TFM acceptance. Keep #1199, #1206, #239, and #557 open with their residual evidence and correctness work. Close #715 into #724 only after the parent records the current metrics and signed-bias caveat; keep #724 open because the future-horizon tyre and continuation measurements remain outstanding. Do not close other live maintenance issues solely to reach a target issue count.
