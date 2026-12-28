# Decision and cache boundaries

## Context

The 2025 Lusail control is a local replay with 500 common draws per decision and 50 dropout samples on eligible N26 calls. The preceding performance work preserved two known future-data dependencies. The release tag v2.7.17 supplies the original comparison.

## Goals / Non-Goals

Keep the same public routes, messages, package requirements and stochastic budgets. Record expected numerical differences explicitly. Exclude retraining, paid inference, the historical CLI script, the separate viewer repository and a release.

## Decisions

1. Filter observations before computing reference statistics or expanding incident windows. Use evidence available at the cutoff and a deterministic fallback when there are no usable laps. Test full, truncated and altered futures with the same seed. Compare the original and corrected 57-lap trace without overwriting the baseline.
2. Keep valid replays usable offline. Give legacy files without corroborating raw data an explicit refresh path and distinguish unchecked files from verified successes. Keep old data until a replacement is complete.
3. Derive timing on a consistent basis for each field comparison. Preserve the existing failure path for unreadable data. Protect cached snapshots from writes and coordinate loads per season. An invalidation must supersede in-flight stale results. A cancelled client must not corrupt state shared with other requests.
4. Synchronize on the actual chart and accessible output. Test the fastest-lap result or domain exception without depending on incidental library warnings.
5. Profile live allocations before changing replay memory. Require exact replay parity on three circuits. Compare the mounted JSON route bytewise with the same status, headers, schema and escaping. Keep the existing route if the gain is unreliable. Use verified local session rosters where available, with FastF1 fallback for unknown data and no substitution of race starters for practice or qualifying.

6. Pass the desktop viewer only the OS startup environment and the local checkout path. The viewer must still be a trusted installation running as the same user. The launcher cannot sandbox it.

## Risks / Trade-offs

A correction to an earlier decision can propagate through memory. Keep the first changed inputs and each resulting decision visible in the comparison. Treat timing and RSS as machine-specific. Avoid growing the cache without bounds or introducing a new runtime service. No uploads of user data.

## Migration Plan

Ship the reviewed Telemetry revision and pin it in the parent. Verify the cross-repository pair before promotion. Preserve compatibility with historical local inputs. Roll back via the matching source and gitlink revisions if a contract breaks.

## Open Questions

None required for reproduction. Reassess the availability of authoritative roster data before publishing any index.
