# Design

## Context

HomePage holds a local selection. SessionLauncher uses SelectorsToolbar, whose queries depend on Year, GP and Session. Home warms on session change and records recent launches on link clicks. Strategy search omits the year and fixes STRATEGY_YEAR at 2025. Shell keys its scroll container by pathname. Navigating among live routes would remount pages and could discard a draft.

## Goals / Non-Goals

Teach the six workflows without needing a session index or credentials. Keep the existing Home launcher, route validators, replay and provider behavior. Exclude live demonstrations, account setup, progress sync and changes to cache policy.

## Decisions

1. Place an inline invitation on Home. Skip and Start acknowledge it through `f1sl.onboarded.v1`. Start offers real setup or direct tutorial access. Add a persistent Help action in the shell that opens the tutorial directly over the mounted outlet. Keep a separate setup action on Home for later edits.
2. Stage setup in local state using `applySelectionPatch` and the existing toolbar. Only this real form may run its normal catalog queries. On Apply, copy a valid selection to Home and a separate versioned browser preference. Use it only to initialize an empty Home launcher. Drop stale dependent values and never merge defaults into route search. Gate the Home Strategy handoff by STRATEGY_YEAR because its current link forwards GP and drivers without a year. Keep prewarm on explicit real session selection through one shared path, at most once on changed session Apply. Never warm on hydration, driver edits or Compare entry. Preserve explicit Compare per [#137](https://github.com/VforVitorio/F1_Telemetry_Manager/issues/137).
3. Lazy-load one dialog with a fixed local 2025 example shared across the following views. Pass typed props to the smallest real component or extract its presentational part if it reads stores, binds global shortcuts or fetches. Keep the preview subtree inert and the guidance controls outside it. Inert alone cannot suppress mount effects.

| Stop | Live route | Preview target and lesson |
| --- | --- | --- |
| Dashboard | `/dashboard` | LapChart plot, selecting a lap point loads telemetry |
| Compare | `/comparison` | ReplayTransport, controlling playback after an explicit comparison |
| Model Lab | `/lab` | ModelRail, choosing a model |
| Strategy | `/strategy` | DecisionBanner, reading a 2025 recommendation |
| Race Analysis | `/race` | TyreChartSwitcher, inspecting tyre data |
| Chat | `/chat` | ExamplePrompts, choosing an example sends it immediately in live Chat. Explain the ChatGPT plan prerequisite on active hosts and local health status otherwise |

4. Clear the ring before changing steps. Resolve exactly one visible target inside the current preview, scroll only that container, then measure after layout. Recompute on scroll, size changes and late rendering. Place the card in free space or stack it outside the preview on narrow screens. Keep text and controls available if the target is missing or ambiguous.

## Risks / Trade-offs

- A saved selection can go stale. Sol checks cascade resets, blocked storage and URL conflicts independently of the preview work.
- A chart import can slow Home or a component can start live work. Sol checks initial transfers and effects against an idle baseline. Astra independently challenges writes, warmups, draft loss and stale geometry in the respective phase.
- A static example cannot teach by interaction. Label it as an example and describe the real click outcome.

## Migration Plan

Ship after all gates pass. Existing profiles without the marker see the inline offer on their next Home visit. Rollback removes the entry points and ignores both keys without clearing other browser data.
