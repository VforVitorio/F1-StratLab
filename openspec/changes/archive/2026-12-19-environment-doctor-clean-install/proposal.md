## Why

#256 tracks two gaps. New users cannot diagnose setup without starting the wizard. CI installs a tool and separately exercises a prepared checkout, so broken first-run downloads can go unnoticed.

## What Changes

- Add a read-only f1-strat --doctor command with actionable exit status.
- Extend the manual nightly data tier with an isolated installed CLI cold and warm run.
- Document the diagnosis and verify both source and packaged entry points.

## Capabilities

### New Capabilities
- `install-readiness`: diagnose the environment and exercise first-run setup.

### Modified Capabilities
None.

## Impact

CLI, setup, packaging, testing and CI. No changes to agent decisions, provider selection, release publication or training.
