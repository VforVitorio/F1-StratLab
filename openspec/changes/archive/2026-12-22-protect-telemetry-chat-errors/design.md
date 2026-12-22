# Design

## Context

The configuration resolver already has a fixed public message. The endpoint currently trusts the exception text.

## Goals / Non-Goals

Preserve guidance, status codes and event order. Leave provider selection unchanged.

## Decisions

Return the constant directly in each configuration error handler. Exercise both streams and all three JSON responses with a private marker in the exception.

## Risks / Trade-offs

Callers receive the same guidance for every invalid provider. A diagnostic string cannot change the public response.
