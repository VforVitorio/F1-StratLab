# Change: Backlog and pull request governance

## Why

The repository has many open issues whose type, parent epic, milestone, and intended horizon are unclear. Some issue bodies duplicate work, completed work remains listed as pending, and post-TFG proposals sit beside active maintenance. The repository has no pull request templates or project-level agent instructions, and its data issue template names a label that does not exist. The TFM must not start until unresolved core bugs, security work, and audits have been completed or explicitly retired with evidence.

## What Changes

- Add separate pull request templates for short-lived branches targeting `dev` and promotion pull requests targeting `main`.
- Validate the current pull request body against the template for its base branch and publish a base-specific status that branch protection can require. Handle Dependabot and Release Please through narrowly scoped template-only exceptions; normal CI remains the sole source of test, lint, and typecheck results.
- Initialize the repository with OpenSpec's `spec-driven` schema and document when agents must create, review, and link OpenSpec changes.
- Improve issue templates so bug reports, data issues, features, audits, and epics capture observable acceptance criteria, dependencies, and verification. Use native GitHub sub-issues for epic children.
- Normalize only labels that are unused or demonstrably duplicate, preserving labels consumed by workflows and existing issue history.
- Reconcile epic bodies, child links, and milestones with live issue state. Consolidate only issues whose complete remaining acceptance criteria can be moved to a surviving issue or durable roadmap entry.
- Keep post-TFG proposals in the roadmaps rather than the active maintenance queue. Preserve the Rival Agent as the core v2.8 and TFM workstream.
- Record a pre-TFM exit gate that requires zero unresolved core bug, security, and audit issues before Rival Agent implementation begins.

## Capabilities

### New Capabilities

- `repository-contribution-workflow`: Defines target-specific pull request content, validation, OpenSpec use, and issue intake.
- `issue-backlog-governance`: Defines how active work, future proposals, epics, milestones, and the pre-TFM exit gate are represented.

### Modified Capabilities

None. The repository has no existing OpenSpec capability specs.

## Impact

- Affects GitHub issue intake, pull request review, status checks, labels, milestones, and roadmap references.
- Changes `.github` templates and workflows, `CONTRIBUTING.md`, `CLAUDE.md`, `AGENTS.md`, `scripts/setup-github.sh`, and roadmap files.
- Does not implement the open fixes, security work, audits, or TFM features. It only reorganizes their tracking and defines the gate.
- Does not merge the branch, alter user data, or remove information from closed issues.
