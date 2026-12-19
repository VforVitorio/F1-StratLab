## Context

An installed tool must work without the source tree. The data root and Hugging Face caches must be isolated during installation tests.

## Goals / Non-Goals

Report missing requirements before running. Keep CPU and no-LLM installations supported. Never call a paid model or print credential values.

## Decisions

Dispatch before wizard imports. Distinguish required data and runtime checks from optional web, CUDA and LLM capabilities. Use read-only package metadata, a bounded hardware probe and a local-only LM Studio connectivity check. Report OpenAI key presence only. Use progress and final lap summaries in addition to the process exit code. Keep large downloads opt-in and reuse the downloaded assets for the existing probes.

## Risks / Trade-offs

Hub availability, disk usage and platform-specific wheels can affect first runs. Use an isolated temporary root ending in data and run outside the checkout. Preserve user caches and credentials. Retain the existing public CLI and PMV boundaries.
