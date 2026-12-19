## Context

The host and bundled UI ship together.

## Goals / Non-Goals

Keep text, colours and truncation unchanged. No agent logic changes.

## Decisions

Use plain strings for text and arrays of strings and typed pill or flag objects for composite lines. React owns badge presentation.

## Risks / Trade-offs

Check for double escaping and lost spacing on screen.
