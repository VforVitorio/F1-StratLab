# Tasks

## 1. OpenSpec setup and shared agent guidance

- [x] 1.1 Initialize the local OpenSpec `core` / `spec-driven` workflows and verify this change with `openspec validate repository-backlog-and-pr-governance --strict`.
- [x] 1.2 Add tracked `AGENTS.md` guidance, align `CONTRIBUTING.md`, and update the ignored local `CLAUDE.md` without replacing its existing rules. Both agent paths now point to the same templates and base-specific checks.

## 2. Pull request templates and enforcement

- [x] 2.1 Add the default development template and the promotion template. Verify their sections and template-selection path locally; remote rendering remains pending publication.
- [x] 2.2 Add the base-aware body validator and base-only `pull_request_target` workflow. Render bodies with GitHub GFM before checking visible sections. Verify it does not check out PR code, rejects placeholder-only and invisible Markdown, ignores code/comment/HTML-`pre` examples, publishes `pending`, uses distinct base contexts, validates same-head PR bodies, and refreshes an open sibling when another PR closes.
- [x] 2.3 Give CI read-only contents and PR permissions and disable checkout credential persistence. Keep normal CI as the sole source of test, lint, and typecheck results. Make the base-only PR template workflow the sole status publisher, serialize runs sharing a base/head SHA, dispatch validation for trusted bot updates, restrict auto-update to verified Dependabot PRs, check Release Please identity before generating or pushing its lock, and document possible owner approval for GITHUB_TOKEN-triggered workflows.
- [x] 2.4 Add read-only preflight by default to `scripts/setup-github.sh`; require recent successful base-specific CI and template checks for every same-repository open PR, bind CI runs to the current PR or a same-base sibling sharing its head SHA, base SHA, and repository, bind the template status to the current same-head body fingerprint and a completed run of the single trusted template workflow, fail closed on protection-read errors, unmanaged existing status contexts, foreign app IDs, or concurrent changes, require `--apply`, preserve unrelated protection fields, and test payload conversion and rollback.

## 3. Issue forms and labels

- [x] 3.1 Update bug, data, feature, and epic forms; use `area: data`; include observable acceptance and OpenSpec applicability; verify form labels.
- [x] 3.2 Add the focused audit-finding form for source evidence, scope, acceptance, and verification.
- [x] 3.3 Verify all issue and PR labels. The retired `perf` label had no uses; delete it with five other unused stock labels and retain `do-not-rebase` because automation references it.
- [x] 3.4 Reclassify verified issues with existing labels, including the accessibility issue and #1407, without adding a new type-label system.

## 4. Epics, milestones, and issue consolidation

- [x] 4.1 Link epic children and reconcile parent bodies. Keep #179 and milestone #14 closed, correct the E9 owner to Telemetry, and transfer it to #1407.
- [x] 4.2 Consolidate #245 into #175 and #715 into #724 after moving their complete residual acceptance; correct the current issue status for #1201 and #247.
- [x] 4.3 Draft detailed entries for unscheduled proposals in both tracked roadmaps. Keep already closed #238/#246/#248 as evidence-backed not-planned records with full acceptance in their bodies.
- [x] 4.4 Keep the populated v2.8.0 Rival Agent milestone for #210, #242, #247, and #282; verify native parent links for #210/#247, and document #282 as a standalone contract after removing its stale #281 parent claim.
- [x] 4.5 Rename outcome milestones, close the empty retired milestone #21, correct #14's transfer description, and confirm the remaining open milestones have active or documented future work.
- [x] 4.6 Reconcile Project #2: move reopened issues to Todo, add missing #235 and #557, mark closed #715/#1201 Done, and move stale security cards #223/#227/#228 to Todo because their acceptance remains open and no active PR is implementing it.

- [x] 4.3.1 Promote the roadmap entries before closing remaining open source issues; keep milestone #29 while it contains future issues.

## 5. Pre-TFM gate and final verification

- [x] 5.1 Add the pre-TFM maintenance exit gate and distinguish active maintenance from deferred proposals in both roadmaps.
- [x] 5.2 Validate the current issue and milestone state, strict OpenSpec artifacts, real templates, workflows, shell script, and Git diff.
- [x] 5.3 Record pending live branch-protection activation and the asynchronous body-edit status window. Do not claim template enforcement is active until both branches report recent successful matching contexts.
