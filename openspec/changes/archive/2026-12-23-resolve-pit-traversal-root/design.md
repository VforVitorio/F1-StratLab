## Context

A clean wheel loads the projection module from site-packages. A path relative to that module misses the selected model directory.

## Goals / Non-Goals

Use the shared root in both installations. Keep N15 model construction, scoring and the protected CLI runner untouched.

## Decisions

Cache parsed data by resolved configuration path. Preserve the existing slug conversion and caller-owned fallback.

## Risks / Trade-offs

The adjacent measured tables can still differ by installation. Compare them separately before attributing a projection difference to traversal.

## Verification

A fresh Python 3.11 wheel and checkout read all 24 N15 traversal values. In an offline 2025 Melbourne replay for Norris on lap 20, both used 15.74045 s instead of the previous wheel fallback of 20 s. Over 500 draws the mean total pit loss fell from 22.94651 s to 18.68696 s. Both projected P4 between Russell and Leclerc and recommended staying out.

The separate measured neutralisation rate was 0.0179 in the wheel and 0.0746 in the checkout. See #1501. This comparison establishes pit traversal parity only.
