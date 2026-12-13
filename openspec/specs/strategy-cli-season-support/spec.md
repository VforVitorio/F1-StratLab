# strategy-cli-season-support Specification

## Purpose

Defines the supported season contract for F1 StratLab's public strategy CLI while preserving multi-season access for telemetry, replay, and internal evaluation consumers.

## Requirements

### Requirement: Strategy CLI supports only the 2025 season

The public strategy CLI SHALL reject every requested season other than 2025 before loading race data or initializing predictive models, providers, or strategy inference.

The CLI SHALL also verify the season of the raw race and featured parquet it passes to the runner before the runner initializes predictive models or providers. The raw race's `metadata.json` SHALL declare 2025. The featured parquet SHALL have at least one row, and every row SHALL have `Year` equal to 2025.

#### Scenario: Single-driver strategy launcher

- **WHEN** a user starts a single-driver strategy run from f1-strat
- **THEN** the wizard SHALL validate the selected data as season 2025 before starting the worker
- **AND** the worker request or one-shot fallback SHALL use season 2025

#### Scenario: Head-to-head strategy launcher

- **WHEN** a user starts a head-to-head strategy run from f1-strat
- **THEN** the wizard SHALL validate the selected data as season 2025 before starting the worker
- **AND** the worker request or one-shot fallback SHALL use season 2025
- **AND** SHALL preserve the selected rival

#### Scenario: Preflight before every interactive dispatch

- **WHEN** the wizard is about to send a request to a worker or dispatch the one-shot fallback
- **THEN** it SHALL complete the 2025 season preflight before dispatch, including when reusing a warm worker

#### Scenario: Unsupported strategy season

- **WHEN** a user invokes f1-sim with any season other than 2025
- **THEN** the command SHALL exit with argument-error status 2
- **AND** SHALL identify the requested season and state that strategy CLI inference supports 2025 only
- **AND** SHALL exit before loading race data or initializing predictive models, providers, or the strategy engine

#### Scenario: Unsupported season without LLM synthesis

- **WHEN** a user invokes f1-sim with --no-llm and a season other than 2025
- **THEN** the same unsupported-season rejection SHALL apply

#### Scenario: Supported season with custom data paths

- **WHEN** a user invokes f1-sim for season 2025 with --raw-dir, --featured, or both and the selected files establish that both inputs are from 2025
- **THEN** the command SHALL preserve each supplied data-path override

#### Scenario: Effective data contains an unsupported season

- **WHEN** the requested season is 2025 and the selected raw metadata declares another year or any row in the featured parquet has a year other than 2025
- **THEN** f1-sim SHALL exit with argument-error status 2 and identify the input that violates the 2025 limit
- **AND** SHALL reject the run before initializing predictive models or providers, including with --no-llm

#### Scenario: Effective data season cannot be verified

- **WHEN** the selected raw race has missing, unreadable, or invalid season metadata, or the featured parquet is unreadable, empty, lacks `Year`, or has a missing `Year` value
- **THEN** f1-sim SHALL exit with argument-error status 2 and identify the input it could not verify
- **AND** SHALL reject the run before initializing predictive models or providers

#### Scenario: Grand Prix argument contains a path

- **WHEN** the Grand Prix argument contains a path separator or traversal syntax
- **THEN** f1-sim SHALL exit with argument-error status 2 before loading race data

### Requirement: Historical non-strategy surfaces remain multi-season

The strategy CLI season restriction SHALL NOT restrict year selection for telemetry-only queries, replay-only surfaces, or direct internal evaluation and research use of the shared inference engine.

#### Scenario: Historical telemetry query

- **WHEN** a user requests telemetry-only data for an available non-2025 season
- **THEN** the existing season-selection behavior SHALL remain available

#### Scenario: Historical replay without strategy

- **WHEN** a user starts a replay-only run for an available non-2025 season
- **THEN** the replay SHALL remain available under existing data-availability rules

#### Scenario: Internal evaluation uses the shared engine

- **WHEN** an internal evaluation or research workflow calls the shared inference engine directly
- **THEN** the product CLI season restriction SHALL NOT be applied to that call
