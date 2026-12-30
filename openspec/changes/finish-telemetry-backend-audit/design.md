# Design

## Context

Telemetry dev includes #58. Six REST routers and optional MCP share race data. The parent provides strategy and replay code. CI also targets an older pinned parent.

## Goals / Non-Goals

Preserve the deployed API paths and provider isolation. Keep supported historical seasons, cache keys, model outputs and tool identifiers stable. Exclude onboarding, 3D work and model changes.

## Decisions

Split the work by responsibility. Sol owns HTTP contracts, stream lifecycle and shared data independently. Integrate changes to shared endpoint modules by function and regenerate types after integration. Validate inputs before opening a stream and keep the named chat and data-only simulation formats. Keep legacy routes unless evidence permits removal. Use measured parity to decide batching and summary reuse. Use an isolated container project to verify persistent data.

## Risks / Trade-offs

The pinned parent can hide compatibility failures. Exercise both that version and the current checkout. Treat transport cancellation, data leakage and API compatibility as independent review targets. Roll back each change independently if parity fails.

## Measurements

The pace-range comparison exercised the strategy router through HTTPX ASGI with local parquets and N25 artifacts. Each race had six alternating warm requests per version after the first request. The reference was Telemetry b57bb12. The results agreed exactly on 150 rows, including 142 predictions with uncertainty bands and eight missing predictions.

| Race and driver | Warm reference | Warm candidate |
| --- | ---: | ---: |
| Lusail 2025, NOR | 669 ms | 648 ms |
| Monza 2024, LEC | 1,116 ms | 1,001 ms |
| Singapore 2023, ALO | 1,011 ms | 986 ms |

The first Lusail request took 11.789 s and 10.913 s in separate processes. Monza loaded a different season with the model already warm in 6.177 s and 5.588 s. Cold values are single observations. Individual warm samples varied. Keep the one-time driver selection and per-lap cutoff. A model batch would require separate evidence of identical uncertainty estimates.

The image fallback reused a prepared prompt in a local provider test. One summary, an unsuccessful vision request and its text retry required three calls. Independent turns still summarize their own input because a user can edit history or change providers.

Historical metadata covers 2022 through 2025. Refresh the source and verify the roster and layout lengths before supporting another season. Strategy inference retains its narrower supported seasons.

## Causal distance and compatibility

Use a positive integer schedule in the race metadata when present. Otherwise use the bundled calendar, based on the pinned F1DB layout lengths and scheduled lap overrides. The maximum recorded lap is not a forecast input. Without either source the requested lap is a lower bound and legacy fuel readings are preserved.

Replaying the first 15 laps with and without subsequent rows preserved the state, predicted time and interval in Lusail 2025, Monza 2023 and Melbourne 2025. The final comparison covered 352 rows across seven races. All 150 control rows matched. In Melbourne 2025, Monza 2023, São Paulo 2024 and Spielberg 2025 the scheduled distance differed from the recorded finish. Twenty rows changed, by at most 0.069 s for the prediction and 0.178 s for a confidence bound. The same 18 predictions were absent in both versions.

Retain the direct chat routes and stage lookup for compatibility. Keep idle comments out of the legacy plain-text stream. A disconnected replay stops before the next lap. A synchronous inference already under way can finish. Unsupported native ChatGPT providers fail before stream setup on older parent versions. The web client and tools keep the four telemetry operation identifiers.
