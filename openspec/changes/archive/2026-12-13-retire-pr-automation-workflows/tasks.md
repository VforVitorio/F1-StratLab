# Tasks

## 1. Retire automatic labeling

- [x] 1.1 Remove the labeler workflow, its mapping, and the mapping-only test; verify no active tracked reference expects automatic path labels.
- [x] 1.2 Update contributor and CI guidance to state that area labels are applied manually or by Dependabot where configured; verify both pages match the workflows and label configuration.

## 2. Retire automated PR-template status validation

- [x] 2.1 Remove the PR-template workflow and its dispatch callers from auto-update and Release Please; verify no active workflow dispatches the removed workflow and remove permissions used only for dispatch.
- [x] 2.2 Remove status publication from the standalone template-policy helper and its status-specific tests while retaining a read-only manual check; verify no code path posts a PR-template commit status.
- [x] 2.3 Update the setup-github preflight and its tests to require only current CI checks; verify no branch-protection setup path requires the retired template status.
- [x] 2.4 Update AGENTS.md, CONTRIBUTING.md, and CI documentation to distinguish human-facing Markdown templates from automated status checks; verify the templates themselves remain present.

## 3. Prune the proven duplicate test

- [x] 3.1 Remove the five redundant no-raise cases from `test_one_null_reading_does_not_raise`; update the module explanation to reflect the stronger `N/A` assertion and verify both tests use the same five fields and `_weather_rows` call.

## 4. Integration verification

- [x] 4.1 Run `openspec validate --strict`, `git diff --check`, and targeted searches for retired workflow names; record that tests and GitHub Actions were not executed in this local audit pass.
