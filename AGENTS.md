# F1 StratLab agent instructions

## Branch and pull request workflow

- Read `CONTRIBUTING.md` and the local project guidance before changing code.
- Use a short-lived branch and target `dev`. Promote reviewed work from `dev` to `main` with the promotion template.
- Select the Markdown template for the actual base branch. The repository does not run automated PR-template body validation or publish a `pr-template-*` status. Normal CI uses `test-dev`/`lint-dev`/`typecheck-dev` or `test-main`/`lint-main`/`typecheck-main`.
- GitHub currently does not report required status-check contexts for `main` or `dev`. Do not claim CI checks are enforced until GitHub confirms them; use the setup script's read-only preflight before applying branch rules. Never fabricate or bypass a status.
- Do not commit or push. The repository owner runs those commands.
- Do not add AI or assistant attribution to GitHub or Git history.

## OpenSpec

- The repository uses OpenSpec with the `spec-driven` schema and English artifacts.
- After a fresh clone, install local agent workflows with `openspec init --tools codex --profile core --language en` and `openspec init --tools claude --profile core --language en`. The CLI and change specs are versioned; generated skill copies remain local.
- For behavior, security, public or data contracts, migrations, or multi-surface changes, create an OpenSpec change before implementation. Link the approved change in the development PR.
- A finished plan requires explicit user approval before implementation unless the user has already authorized that implementation.
- For routine dependency bumps, documentation-only edits, and tracker-only maintenance, state why OpenSpec does not apply in the PR template.

## Issue and roadmap hygiene

- Keep open issues limited to actionable work or decisions. Store unscheduled ecosystem ideas in the public roadmap until they have an agreed deliverable.
- Use native GitHub sub-issues for epic children. Keep issue acceptance criteria in the surviving issue before closing a duplicate or deferred source issue.
- Do not mark fixes or audits complete until evidence is on `main` with required checks green. A documented, evidence-backed `not planned` decision is a valid retirement.
- Do not begin Rival Agent TFM implementation until the pre-TFM maintenance exit gate in the roadmaps is satisfied.
