## Context

The CLI wizard already asks per run. Telemetry is independently deployed and caches clients.

## Goals / Non-Goals

Prevent accidental provider calls. Preserve deterministic execution, explicit overrides and per-process isolation. Do not store credentials or change strategy decisions.

## Decisions

Use F1_LLM_PROVIDER in the existing .env for persistence. Keep one-run overrides temporary. Never infer consent from an API key. Keep LLM_PROVIDER as a chat-only legacy setting. Use a shared lightweight resolver in the parent and a compatible boundary in standalone Telemetry. Prompt at interactive launch or selection, never in server requests or workers. Keep backend startup and non-LLM routes available.

## Risks / Trade-offs

Unconfigured LLM runs must now choose. Verify cold starts, cached clients and missing, blank, invalid and conflicting settings with outbound traffic blocked. Roll back with the paired parent and submodule revisions.
