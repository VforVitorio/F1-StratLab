# Design

## Context

See `proposal.md` for the audit findings. The current CI has 1,876 collected test nodes and 1,528 executed tests in a recent green run. Several regression guards depend on model files or Parquet data, while the parent and Telemetry CI jobs use different checkouts and test selections.

## Goals / Non-Goals

**Goals:**

- Make critical test preconditions observable and fail unexpected import or subprocess errors.
- Keep data-backed integration coverage and make independent structural and contract checks runnable without those artifacts.
- Preserve existing CI result contexts and only skip work after its dependencies are verified.
- Bound all Telemetry provider request timeouts to a value the supported socket runtimes can represent.

**Non-Goals:**

- Remove whole test modules based on apparent duplication.
- Skip Telemetry Python jobs for webapp-only changes without an isolated run measurement.
- Change race strategy, model outputs, or API response shape.

## Decisions

- Mark the import-cost probes as data-tier and skip only when the known routing metadata is absent. In data-capable runs, require the production import subprocess to exit successfully and emit its complete result schema.
- Replace broad dependency skips with explicit handling for packages that are genuinely optional or conditional. Keep network-dependent tiktoken failures skippable only for known request errors.
- Coordinate streaming tests through events from the actual sender and socket doubles. Assert that the blocked state and latest queued payload were reached before evaluating latency and backpressure.
- Split Telemetry source-scoping checks from the Parquet-dependent integration module. Assert each frame-passing call is scoped, and test the core scoping behavior with synthetic two-race frames.
- Strengthen endpoint tests with expected timeout, mandatory-stop, pit-lane, and cached-frame values. Use synthetic Parquet for deterministic pit-lane and cache assertions, and run the Austin endpoint against local Parquet as a real-path check.
- Keep chat-completion timeouts configurable up to 86,400 seconds. Reject larger finite values because supported socket runtimes can fail when asked to represent them.
- Require both collected and non-skipped test counts to remain at least 90% of the observed CI baseline. The baseline is 1,876 collected and 1,528 executed cases on Python 3.11 and 3.12 at commit `5036a765`.
- Keep the Telemetry parent-source checkout pinned. Update the SHA to the parent main revision being verified, rather than following a moving branch.
- Add `scripts/prerender_docs.mjs` to CodeQL's JavaScript path filter and grant that filter job read-only pull-request access. Trigger mypy for Python files and stubs under all of `src/` and `scripts/`, plus dependency and workflow configuration. This conservatively includes local imports outside `src/rag/` while skipping docs-only and UI-only changes. Retain Telemetry Python jobs on webapp-only changes until a dedicated run measures the trade-off.

## Risks / Trade-offs

- **Test fixture drift** → use only the metadata fields read during import and keep the import subprocess as the consumer under test.
- **Data-backed coverage remains unavailable in some CI jobs** → keep those tests explicitly marked and run their real local data path where present.
- **Parent-source pin can become stale again** → record the exact parent commit in the job and refresh it deliberately when the integration target changes.
