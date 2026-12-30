# Proposal

## Why

Telemetry #58 asks for a small, maintained type-checking surface and stronger evidence at the HTTP boundary. The current submodule has no mypy configuration, and several routers have unit tests without a representative success and error exercised through the production FastAPI application.

## What Changes

- Add a targeted mypy check for backend models, utilities, and chatbot services, installed and locked through the existing lightweight CI dependency group.
- Inventory existing mounted and isolated coverage before adding tests. Cover a successful response and a representative error contract for each of the six mounted REST routers, including chat and simulation stream termination.
- Keep type-checking endpoints, changing public schemas, and updating generated TypeScript out of scope until #54 settles the API contract.
- Report isolated-test skips by reason and require the mounted boundary selection to execute without skips.

## Capabilities

No product capability changes. The change adds development tooling and tests only. `skip_specs: true` is set in `.openspec.yaml`, so no product spec delta is created.

## Impact

The implementation and CI checks are in F1_Telemetry_Manager. F1 StratLab receives the OpenSpec record and, after Telemetry `dev` is green, a submodule pointer to that merged `dev` revision. Expected Telemetry files include `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`, targeted type annotations if mypy reports a real issue, and focused tests under `tests/`. No API, model-provider, or frontend behavior is intended to change.
