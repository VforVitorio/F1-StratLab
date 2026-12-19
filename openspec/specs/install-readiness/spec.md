# install-readiness Specification

## Purpose
Check local prerequisites before first use and verify that the installed CLI can run a race from an empty cache and repeat it offline.

## Requirements

### Requirement: Diagnose installation
The launcher SHALL provide f1-strat --doctor without entering the wizard, downloading assets, running inference or revealing secrets. It SHALL report Python, dependencies, source submodule or installed layout, dotenv and provider status, CPU/CUDA, space and required assets.

#### Scenario: Missing requirements
- **WHEN** a required prerequisite is missing
- **THEN** the command exits nonzero and explains how to repair it

#### Scenario: Deterministic installation
- **WHEN** the installed CLI is ready for deterministic use without a GPU, submodule checkout or provider
- **THEN** the diagnostic succeeds and distinguishes optional capabilities

### Requirement: Clean-install verification
An opt-in CI job SHALL exercise the installed tool at the selected revision with no inherited application data or model credentials.

#### Scenario: Cold and warm execution
- **WHEN** the operator enables the first-run verification
- **THEN** the installed executable downloads the required assets and produces a real Melbourne recommendation without an LLM
- **AND** diagnostics pass after setup and an offline repeat succeeds without redownloading

#### Scenario: False success
- **WHEN** a requested lap fails or the expected summary is missing
- **THEN** the job fails even if the command exits zero
