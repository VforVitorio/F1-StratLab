## Context

The four ECharts plots share a pointer hook. The pace table already has a focusable scroll region.

## Goals / Non-Goals

Reuse existing values and overlays. Do not change data contracts, timing, prediction or chart styling beyond visible focus.

## Decisions

Focus alone leaves live readings intact. Keep the chosen data coordinate during updates, remap it to the chart, and discard invalid selections. Use one focus stop per plot and one for the table. Give keyboard users an accessible name, instructions and readings without announcing each tick. Preserve native Tab.

## Risks / Trade-offs

Scrolling can move the selected cell out of view. Keep it visible during keyboard inspection and respect independent user scrolling. Compare the rendered result against pointer readings and test backward seeks.
