# Spec Delta

## Purpose

This capability makes development and promotion pull requests reviewable in the same way across Codex, Claude Code, and human contributors.

## ADDED Requirements

### Requirement: Pull requests use a template that matches the base branch

Human-authored pull requests targeting `dev` MUST record the change, related issue or reason for none, OpenSpec change or reason it does not apply, verification evidence, and known risks. Pull requests targeting `main` MUST list included pull requests, issue outcomes, verification on the promotion result, and release follow-up.

#### Scenario: Development pull request
- **WHEN** a human opens a pull request with base branch `dev`
- **THEN** the development template requests related work, OpenSpec applicability, verification, and risk

#### Scenario: Promotion pull request
- **WHEN** a human opens a pull request with base branch `main`
- **THEN** the promotion template requests included pull requests, issue outcomes, verification, and release follow-up

### Requirement: Incomplete human pull requests fail template validation

A human pull request targeting `dev` or `main` MUST receive a failing base-specific template status (`pr-template-dev` or `pr-template-main`) when any required section is missing or has no reviewable visible content after GitHub GFM rendering. Branch rules MUST require this context and the matching base-specific CI checks. Normal CI remains the sole source of test, lint, and typecheck results.

#### Scenario: Required section is empty
- **WHEN** a human pull request omits a required section or leaves its placeholder unchanged
- **THEN** after the triggered validation completes, the matching base-specific PR-template status fails and the required check blocks merging

#### Scenario: Headings appear only inside a code block
- **WHEN** a pull request contains all required headings only inside fenced Markdown
- **THEN** the validator treats those headings as examples and fails the required template status

#### Scenario: Valid GFM ATX heading
- **WHEN** a required section uses a level-two ATX heading with up to three leading spaces and optional closing hashes
- **THEN** the validator recognizes the heading rendered by GitHub

#### Scenario: Required sections are completed
- **WHEN** the author fills each required section with reviewable content
- **THEN** the matching base-specific status passes for the current pull request head

#### Scenario: An inline code marker contains comment punctuation
- **WHEN** prose includes a matched inline code span containing `<!--`
- **THEN** the validator treats the marker as code and continues parsing visible sections

#### Scenario: Headings appear only inside an HTML comment
- **WHEN** a pull request contains all required headings only inside a multiline HTML comment
- **THEN** the validator treats those headings as hidden and fails the required template status

#### Scenario: Headings appear only inside an HTML pre block
- **WHEN** a pull request contains required headings and prose only inside an HTML `<pre>` block
- **THEN** the validator treats them as examples and fails the required template status

#### Scenario: Required sections contain only invisible Markdown or placeholders
- **WHEN** a required section contains only an empty Markdown link or a `- TODO` list item
- **THEN** the validator treats the section as incomplete and fails the required template status

#### Scenario: Reference metadata has no visible text
- **WHEN** a required section contains only an empty reference link or its single-line or multiline definition
- **THEN** the validator treats the section as incomplete while preserving references with visible link text

### Requirement: Shared template status covers open same-head pull requests

After validation completes, the template status MUST reflect every currently open same-base pull request sharing the head SHA. The base-only PR template workflow MUST be the only publisher of these statuses. Runs sharing a base and head SHA MUST be serialized without cancelling the active run. Closing a sibling MUST schedule recalculation for the remaining open pull requests.

#### Scenario: An open sibling has incomplete sections
- **WHEN** two open pull requests to the same base share a head SHA and either body is incomplete
- **THEN** the shared status fails after the validation run completes

#### Scenario: A sibling closes
- **WHEN** one of several same-head pull requests closes
- **THEN** the workflow recalculates the status for the remaining open pull requests

#### Scenario: An incomplete sibling moves to another head
- **WHEN** an incomplete same-head pull request changes its head while another pull request remains on the original SHA
- **THEN** the remaining pull request may keep the old failing status until a body edit schedules a new validation for that SHA

### Requirement: Authors wait for body validation after edits

Body, head, or base changes MUST schedule a new template-policy run. A run whose expected base or head no longer matches the current PR MUST exit before publishing a status. Because GitHub updates the status asynchronously and may briefly retain the previous result, authors and reviewers MUST wait for a completed policy run after the latest change before merging.

#### Scenario: PR body changes
- **WHEN** an author edits the pull request body
- **THEN** the author waits for the newly scheduled template-policy run before requesting merge

#### Scenario: An event references a stale base or head
- **WHEN** the current PR base or head SHA differs from the values in a validation event
- **THEN** the validator exits without publishing a status for the current PR head

### Requirement: Base pushes refresh template validation

When `main` or `dev` advances, the auto-update workflow MUST dispatch template validation for every open same-repository pull request targeting that base.

#### Scenario: Base branch advances
- **WHEN** a commit is pushed to `dev` or `main`
- **THEN** the auto-update workflow requests a fresh template validation for every open same-repository PR to that base

### Requirement: Auto-update changes only eligible Dependabot branches

The auto-update workflow MAY call GitHub's update-branch operation only for a same-repository PR authored by `dependabot[bot]` account ID `49699333` from a `dependabot/` branch, with `area: deps` or `area: ci-cd`, and without `do-not-rebase`. It MUST NOT update human-authored branches.

#### Scenario: Human PR has a dependency area label
- **WHEN** a human-authored PR touching a dependency file is open during a base update
- **THEN** the workflow leaves its branch unchanged and requests template validation

#### Scenario: Eligible Dependabot PR needs a base update
- **WHEN** an eligible same-repository Dependabot PR is open during a base update
- **THEN** the workflow may update its branch and requests template validation after the current head is confirmed

### Requirement: OpenSpec use is declared in development pull requests

Changes that alter user-visible behavior, security boundaries, public or data contracts, migrations, or multi-surface behavior MUST link an approved OpenSpec change. A development pull request that does not need a spec MUST state why in its OpenSpec section.

#### Scenario: Behavior change has a spec
- **WHEN** a development pull request changes behavior or a contract
- **THEN** its OpenSpec section links the relevant change and approval

#### Scenario: Mechanical change does not need a spec
- **WHEN** a development pull request is a routine dependency, documentation-only, or tracker-only change
- **THEN** its OpenSpec section states that it is not applicable and gives the reason

### Requirement: Trusted automation receives a scoped template status

Only same-repository Dependabot PRs authored by account ID `49699333` and the exact Release Please PR authored by account ID `41898282` are exempt from human prose. All other bots MUST complete the human template. Trusted workflows MUST request validation through `workflow_dispatch` on the matching base branch, and only the PR template workflow may publish template statuses. Normal CI remains required.

#### Scenario: Dependabot update
- **WHEN** the authenticated pull request author is Dependabot and its source is a same-repository `dependabot/` branch
- **THEN** the workflow publishes a successful `pr-template-dev` or `pr-template-main` status while normal CI remains required

#### Scenario: Release Please update
- **WHEN** the authenticated pull request author is GitHub Actions and its source is the expected Release Please branch targeting `main`
- **THEN** the pull request receives a successful `pr-template-main` status while normal CI remains required

#### Scenario: Unknown bot pull request
- **WHEN** another bot opens a pull request without the required human template
- **THEN** the matching base-specific PR-template status fails

### Requirement: Release Please validation follows lockfile synchronization

The Release Please workflow MUST request template validation only after lock preparation succeeds. If the lock changes, it MUST wait for successful publication before dispatching `pr-template-main` validation.

#### Scenario: Lock publication fails
- **WHEN** Release Please changes the lockfile but the lock publisher fails
- **THEN** the Release Please workflow does not dispatch template validation, and normal CI remains the merge gate
