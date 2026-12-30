# Design

## Context

Telemetry is pinned at 9b5190b in F1 StratLab. Its backend runs on Python 3.11 with uv. The submodule has no mypy configuration. The existing CI has a lightweight `test` job and a full `api-boundaries` job which checks out a pinned F1 parent source and fails if selected mounted tests are skipped.

`backend.main.app` mounts six REST routers for telemetry, circuit domination, comparison, chat, strategy and strategy warmup. The optional `/mcp` mount is separate. The live OpenAPI document currently has 35 `/api/v1` operations. Existing tests cover isolated service behavior and some paths through the production app. The mounted fixture currently lives in the security-boundary test module. The warmup tests depend on parent modules and PyArrow, so some are expected to skip in the lightweight job.

## Goals / Non-Goals

**Goals**

- Type-check only `backend/models`, `backend/utils` and `backend/services/chatbot` in the first tranche.
- Demonstrate one representative success and one appropriate error contract for each of the six mounted REST routers, reusing existing coverage where it already proves the same thing.
- Exercise chat and simulation stream completion and terminal-error behavior through the production app.
- Make isolated-suite skips visible by reason and require the selected mounted-boundary tests to execute with zero skips.
- Keep code and CI changes in F1_Telemetry_Manager. Persist the OpenSpec and the merged Telemetry `dev` gitlink in F1 StratLab `dev`, with required checks green in both repositories.

**Non-Goals**

- Type-check endpoints or revise API schemas before #54 settles.
- Change response bodies, status codes, OpenAPI operation IDs, frontend types, or legacy route availability.
- Add one new test for every OpenAPI operation or run a broad test-suite rewrite.
- Change F1 StratLab application code, update either `main` branch, close #58, or publish a release as part of this change.

## Decisions

1. **Targeted static checking.** Add mypy to the existing lightweight CI dependency group and lock it in `uv.lock`. Run the check in the existing full `api-boundaries` job, which already checks out the pinned parent source needed by `backend/utils/race_state_builder.py`. Make that parent root visible to mypy through `MYPYPATH`. Configure the initial file scope in the submodule's `pyproject.toml` for models, utilities and chatbot services. Keep any external-stub accommodation narrow and evidence-based. If diagnostics require source edits, limit them to type annotations or behavior-preserving typing fixes within that scope.
2. **Mounted application boundary.** Use `backend.main.app` for contract tests so router registration, middleware, path prefixes, authentication and response serialization are real. Use the existing loopback-only test harness, synthetic data and fake provider. Patch a service collaborator only where a deterministic contract test requires it, never the route response itself.
3. **Representative coverage.** Build a short route-to-test matrix from the current OpenAPI document and existing tests. For each of the six routers, prove one useful success response and one appropriate error response. Standard HTTP errors must assert status and response envelope. Streaming errors must assert the documented terminal SSE event and closure. Include successful simulation stream termination. Reuse an existing test instead of adding a duplicate.
4. **CI split and skip accounting.** Run the isolated unit suite with `pytest -ra` so skipped modules and reasons are visible when the parent source is absent. Add the mounted contract tests to the existing full `api-boundaries` selection, retain its no-skip assertion and record collected, passed and skipped counts for both jobs. Keep the existing selectors intact.
5. **No product spec delta.** This change adds static tooling and test evidence without changing product behavior or API contracts. `.openspec.yaml` therefore declares `skip_specs: true`.
6. **Parent integration.** After the Telemetry PR merges to `dev`, update only the F1 StratLab `dev` branch to record the OpenSpec and the exact merged Telemetry `dev` revision. Verify its parent CI and merge that PR only when green. Do not promote the pin to parent `main`.

## Risks / Trade-offs

- The `api-boundaries` job uses a pinned parent checkout that lacks some newer parent strategy-startup helpers. Test the mounted warmup contract with a narrowly patched preparation collaborator when necessary, while retaining the existing full-preparation test and reporting its skip reason. Do not update the parent pin to make this issue pass.
- Mypy can surface third-party typing gaps. Avoid broad `ignore_missing_imports`, `ignore_errors`, or untyped endpoint expansion. Resolve only demonstrated blockers in the selected initial scope.
- Mounting the full application imports more dependencies and requires the parent source. Keep those contract tests in the full boundary job and make any lightweight-job skip explicit.
- The contract matrix protects representative behavior. It does not claim exhaustive coverage of all 35 API operations.

## Outcome so far

Telemetry PR #282 merged to Telemetry `dev` at b57bb12ab2f48e80050f2228cfb4f17cc231a768. Its required checks passed, including the isolated test job (252 passed, 16 skips shown with reasons), the mounted boundary job (139 passed, zero skips), and mypy (13 files). Parent PR #1565 merged this OpenSpec and the matching Telemetry `dev` gitlink to F1 StratLab `dev` at 9997f71879ddeecf0202ac9f73f8c888f14f472c. Parent CI passed. Issue #58 remains open for its later promotion to `main`. Neither `main` branch has been changed.
