# Spec Delta

## Purpose

This capability keeps the GitHub tracker limited to work with a clear owner, scope, and acceptance path while preserving deferred ideas in the public roadmap.

## ADDED Requirements

### Requirement: New issue reports include evidence and acceptance criteria

Bug and data issue forms MUST request enough information to reproduce or verify the reported condition. Feature and engineering-task forms MUST state an observable outcome, scope, dependencies, and verification criteria without requiring an implementation design.

#### Scenario: Bug report is filed
- **WHEN** a contributor files a bug report
- **THEN** the form requests reproduction steps, expected and actual behavior, affected component, environment, and safe diagnostic evidence

#### Scenario: Data issue is filed
- **WHEN** a contributor files a data issue
- **THEN** the form requests the source and immutable dataset revision, expected and observed values, and a safe reproduction sample

#### Scenario: Feature or task is filed
- **WHEN** a contributor files a feature or engineering task
- **THEN** the form requests an outcome, acceptance criteria, dependencies, and verification without mandating implementation choices

### Requirement: Epic work is linked through native sub-issues

An epic MUST identify its objective, scope, dependencies, and closure criteria. Work items that belong to the epic MUST be linked as native GitHub sub-issues rather than maintained only as checkbox text in the epic body.

#### Scenario: Epic is created
- **WHEN** an epic has one or more actionable work items
- **THEN** each work item is linked to the epic as a native sub-issue

#### Scenario: Epic child work changes
- **WHEN** a child issue is completed, deferred, or moved to another parent
- **THEN** the epic's live sub-issue state and closure criteria reflect that change

### Requirement: Deferred proposals are not treated as active implementation work

Work without a scheduled deliverable MUST remain in the roadmap or an explicitly deferred milestone. A roadmap-only proposal MAY have an empty milestone, and MUST NOT require placeholder issues solely to keep the proposal visible. Closing or consolidating issues MUST preserve their remaining acceptance criteria and dependencies in a surviving issue, roadmap entry, or linked closed issue.

#### Scenario: Future repository proposal is not scheduled
- **WHEN** a proposal such as Gridmind, box-bot, or PitLab has no scheduled core-repository deliverable
- **THEN** the roadmap retains the proposal and its boundary, and the tracker has no implementation tickets created only as placeholders

#### Scenario: Duplicate issues are consolidated
- **WHEN** two issues contain overlapping work
- **THEN** all distinct acceptance criteria and dependencies are moved to the surviving issue before the duplicate is closed

### Requirement: TFM implementation waits for the maintenance exit gate

Rival Agent TFM implementation MUST NOT begin while the core repository has unresolved bug, security, correctness, or audit issues. An issue may leave that open-work set only after its work reaches `main` with required checks green or after an evidence-backed decision records that the proposed code change is not planned.

#### Scenario: A maintenance issue remains unresolved
- **WHEN** a core bug, security, correctness, or audit issue is open
- **THEN** the TFM implementation gate remains closed

#### Scenario: A maintenance issue is resolved or retired with evidence
- **WHEN** the issue is merged to `main` with required checks green or closed with an evidence-backed not-planned decision
- **THEN** it no longer blocks the TFM gate, while any deferred feature scope remains in the roadmap
