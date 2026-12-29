# Design

## Context

Telemetry main d1bfbd6 already compresses scripts, splits routes and reuses qualifying sessions. Vite reports 378.15 kB gzip for the shared useFirstPaintAnimation chunk. The manifest includes it for ComparisonPage and excludes it from Home. Its name says nothing about the cost of the hook itself. Ten components import echarts-for-react. Both registerEcharts and individual consumers can pull in the full runtime.

ComparisonToolbar requests drivers. An index hit avoids parsing. A miss constructs SessionData through the same two-entry, process-local cache used by Compare. Dashboard calls prewarmTelemetry. Comparison only re-exports it. The existing POST returns 202 before the parse finishes.

## Goals / Non-Goals

Reduce bytes on first chart and visible wait after Compare independently. Preserve the existing query gate, parallel reads, session locks, data and playback. Exclude new dependencies, backend cache redesign, onboarding, 3D and live model traffic.

## Decisions

1. Sol measurement owns production traces. Serve matching builds with gzip and a fresh browser profile. Use one backend worker, fixed local 2025 qualifying and race data, and record versions and hardware. Keep disk data fixed. Restart the backend for cold memory and repeat for warm memory. Measure browser caching separately. Alternate baseline and candidate at least five times per relevant case. Record raw samples, medians and ranges. Repeat if results overlap materially.
2. Sol data owns driver selection. Test index hits and fallback, immediate click and a two-second pause. Count driver lookups, warmup POSTs, comparison requests and actual loads. Measure selection to usable chart and click to usable chart. Prefer no change if selection already loads the session. Otherwise try the existing helper once on a valid user transition, never on render. Suppress duplicate keys, avoid stale results and verify normal retry. Do not equate 202 with completion or browser cancellation with stopping work.
3. Sol charts owns imports. Compare echarts/core and echarts-for-react/core with the current runtime. Inventory series, components, renderer, themes and imperative calls before registration. Check direct imports and duplicate runtimes in the built graph. Avoid forced chunk splitting without measured benefit.
4. Keep a candidate only for repeatable improvement beyond baseline noise in its target metric, with no material regression elsewhere. Require fewer actual transferred script bytes for charts and lower cold click wait with a pause for preparation. Reject extra comparison requests, redundant parses, degraded immediate or warm paths, visible regressions or uncontrolled speculative loads. Verify both together if retained.

## Risks / Trade-offs

A warmup can evict useful data when users abandon selection. Include abandoned and rapid session changes. Missing chart modules may silently remove features. Compare screenshots and exercise interactions with local fixtures, including chat charts without a provider. Independent Astra review covers cache races, chart parity and evidence quality. Roll back either experiment separately by dropping its edits. If both fail, publish findings only and keep the pin unchanged.

## Outcome

[Telemetry PR #280](https://github.com/VforVitorio/F1_Telemetry_Manager/pull/280) keeps modular ECharts only. The ESM adapter renders all ten chart consumers. The CommonJS entry failed in the browser despite passing type checks.

| Chromium measurement | Original | Shipped candidate |
| --- | ---: | ---: |
| Home JS transfer | 163,368 B | 163,354 B |
| Direct Comparison JS transfer | 555,763 B | 404,289 B |
| Additional JS from Home to Comparison | 397,161 B | 245,701 B |
| Median time to four painted charts and enabled playback | 482.2 ms | 412.8 ms |

Five fresh contexts per transfer scenario used production assets with gzip level 6. Ten alternating pairs used the same local Monaco 2025 qualifying response. Time includes navigation and rendering. It excludes a cold FastF1 parse. Real qualifying and race checks for VER and NOR preserved the payloads and four desktop and mobile captures. Fourteen separate fixture scenarios covered the other nine consumers and their interactions.

Keep the existing Compare gate. Immediate prewarming helped when the user paused for two seconds after selecting the second driver on a cold indexed session. It also sent requests when the driver lookup had already loaded the data. A 200 ms delay suppressed 39 of 40 immediate requests. One still reached the server. In a separate qualifying fallback run the warm candidate was slower in all five pairs. Neither experiment ships. Dashboard retains its existing warmup.
