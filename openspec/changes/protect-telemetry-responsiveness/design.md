# Backend decisions

## Context

The modern tool path already delegates synchronous calls. Legacy chat, comparison and provider probes need independent verification.

## Goals / Non-Goals

Preserve status codes, streaming order, timeout bounds and public schemas. Leave route removal to #54.

## Decisions

Prefer native FastAPI thread dispatch for synchronous handlers. Keep asynchronous orchestration where required. Bound any blocking stream iteration and test disconnects. Check both repositories and generated clients before deleting symbols. Keep uncertain public contracts.

## Risks / Trade-offs

Cancelling a caller does not forcibly stop a blocking library. Verify eventual cleanup, timeout behavior and unrelated liveness using controlled delays. Check startup in fresh processes and compare OpenAPI before promotion.
