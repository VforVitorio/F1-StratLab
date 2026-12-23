## Context

The checkout tracks one reviewed file. Runtime and evaluation used independent paths that missed it in a wheel.

## Goals / Non-Goals

Preserve the measured inputs and all existing numerical fallbacks. Do not copy data into user caches or regenerate the tables.

## Decisions

Install the single source file in the environment share directory. Check the selected data root first, then the checkout or installed copy. Keep explicit file arguments isolated. Key the parsed cache by resolved path. Resolve circuit aliases against the current table.

## Risks / Trade-offs

An override intentionally supersedes the bundled file. Missing data can fall back, while invalid JSON must still surface. Compare seeded no-LLM scores before and after the change.

## Verification

Built a source distribution and installed its wheel in a new Python 3.11 environment. Verified the bundled file against the checkout and compared the undercut band, both neutralised windows, all 24 clean-air and neutralisation lookups, and seven evaluation rows. Tested a configured file, an empty root, an empty home, a missing table and zero observations at Monza.

Offline replay used Norris in 2025, seed 42, 500 Monte Carlo draws per lap and the same N15 inputs. Melbourne lap 20 moved from the fallback 0.0179 to 0.0746 per lap. Both versions recommended staying out and projected P4.

Across Suzuka laps 15 through 26, the previous wheel and checkout differed in candidate scores on eight laps and in the recommendation on lap 17. On that lap the undercut score changed from -0.674 to -1.130 while staying out held at -0.879. The comparison tests installation consistency. It cannot establish which strategy would have won the race.
