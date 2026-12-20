## Context

An accept can complete after stop clears the client list. A kill request can return before the process exits.

## Goals / Non-Goals

Bound shutdown and preserve normal playback.

## Decisions

Serialize admission with the existing client lock. Wait after kill and retain the handle if termination cannot be confirmed.

## Risks / Trade-offs

A delayed child can add one bounded wait during shutdown.
