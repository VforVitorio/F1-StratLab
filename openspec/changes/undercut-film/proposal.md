# Proposal

## Why

F1 StratLab's public landing explains the system through Qatar 2025, while the supplied Monaco film offers a visual story that is not yet connected to the public site or to its real agent outputs. A new `/undercut` route can make one strategic decision legible by following a car part into a prediction and then into the orchestrator's recommendation.

## What Changes

- Add a public `/undercut` route and link it from desktop and mobile navigation.
- Use `Monaco.mp4` as a restrained hero background with a static poster fallback, and provide user-initiated teaser playback with accessible controls.
- Build a continuous, reversible story using the supplied SL-26 model, the site's existing visual system, and chart primitives that can show Monaco-specific data without changing Qatar's historical examples.
- Explain which agent outputs are numeric predictions and which provide context or regulation sources. Make all fictional inputs and any simulated outputs explicit.
- Show a decision comparison only from available engine results. Use the existing Monte Carlo outputs and sampling method where a reproducible offline Monaco scenario can be generated. Use clearly labelled qualitative or illustrative content when it cannot.
- Add a behind-the-scenes section with verified provenance and links to the existing code and canonical documentation.
- Prepare static route metadata, direct-entry behavior, and lazy media and 3D loading for the existing GitHub Pages and Nginx delivery paths.
- Defer editing the central F1 StratLab README and any public release or deployment. A proposed README snippet may be included in this change's documentation.

## Capabilities

### New Capabilities
- `undercut-story`: A responsive, accessible Monaco strategy story connecting the film, SL-26 model, verified or labelled agent signals, and a final strategy decision.

### Modified Capabilities

## Impact

The change is limited to `f1stratlab-web`. Expected areas include `components/App.jsx`, focused reusable chart or navigation code, new UnderCut page and scene components, `scripts/build.mjs`, `scripts/prerender.mjs`, the GitHub Pages workflow, route-specific metadata and sitemap entries, and new lazy-loaded assets under `assets/undercut/`. The central F1 StratLab repository remains read-only. No commits, pushes, merges, releases, deployments, or other external publications are in scope.
