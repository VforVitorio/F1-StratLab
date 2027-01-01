# Maintenance before the strategy audit

## Why

The December checklist predates v2.7.18. Running it verbatim could repeat shipped work or treat skipped tests as evidence for #208. Two dependency PRs also need separate decisions.

## What Changes

- Review [#1576](https://github.com/VforVitorio/F1-StratLab/pull/1576) and [#1482](https://github.com/VforVitorio/F1-StratLab/pull/1482) independently.
- Reconcile the checklist, verify Monte Carlo reference tests in CI and account for race counts by data source.
- Align both READMEs and the public documentation with verified behavior. Validate the deployed pages.
- Hand evidence and unresolved findings to the existing measure-strategy-stability plan.

## Capabilities

### New Capabilities

None. This is a maintenance, verification and documentation plan.

### Modified Capabilities

None. Keep the existing monte-carlo-equivalence contract. Propose behavior changes separately if an audit demonstrates a defect.

## Impact

The coordinator limits the batch to the two proposed updates, verification, small test and documentation corrections, and readiness reporting. Separate Sol owners investigate workflow compatibility, PITWALL, historical claims, test execution, race identity and documentation. No production strategy changes, dataset replacement, TFM implementation or release.
