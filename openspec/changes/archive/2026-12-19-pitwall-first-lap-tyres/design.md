## Context

The completed-lap history is masked per driver. Rewinding can remove previously visible laps.

## Goals / Non-Goals

Show the starting compound without looking ahead or inventing age. Preserve existing replay and strategy semantics.

## Decisions

Keep the numeric compound for compatibility. Source compound_name from the current driver at the replay clock. Preserve unknowns before numeric conversion and invalidate stale caches when necessary. Use the repaired completed row when present. Keep the existing dash for missing information. Check existing consumers before changing the bulk contract.

## Risks / Trade-offs

Check stale data on seek, mixed lap counts, missing tyres and old clients. Compare serialized sizes before and after the change.
