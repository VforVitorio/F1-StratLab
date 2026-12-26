## Context

Arcade already broadcasts a schema 2 clock over loopback. PITWALL and the prepared local Circuit viewer can independently subscribe.

## Goals / Non-Goals

One menu command, an optional fourth window and no model duplication. Simulated sessions, providers and strategy behavior are outside this change.

## Decisions

Keep the choice off until explicitly selected. Require Strategy and a supported 2025 race. Use the existing Circuit entrypoint in attach-only mode. Check local files without importing the renderer. Preserve the current launch and shutdown paths for PITWALL.

## Risks / Trade-offs

Circuit remains an optional sibling installation. Missing assets must give a useful message. If the stream fails to bind, a new follower must not attach to another replay. Child process failures must not stop inference. Verification uses isolated mocks and read-only preflight because the user reserved the first interactive launch and performance check.
