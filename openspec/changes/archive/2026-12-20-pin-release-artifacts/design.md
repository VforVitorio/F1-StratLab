## Context

A version string alone cannot identify the release checkout, Telemetry gitlink or data revision (#294).

## Goals / Non-Goals

Release packaging and first-party assets. Third-party downloads and local overrides remain outside this contract.

## Decisions

Check out the exact release tag and validate its commit, submodule, wheel metadata and packaged Telemetry sources. Pin the shared dataset and model snapshot to a full commit and publish a release manifest.

## Risks / Trade-offs

Preserve established behaviour outside the listed scenarios and exercise the real consumers.
