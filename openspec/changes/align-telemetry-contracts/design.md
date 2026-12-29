# Decisions

## Context

The comparison grid is shared by two drivers. Chat emits structured evidence before provider text. The simulator removed its rival output previously.

## Goals / Non-Goals

Preserve continuous interpolation, existing error handling, event order and compatibility. Exclude lap validity (#54) and new rival forecasts.

## Decisions

Choose the nearest distance and the earlier sample at midpoints. Derive summaries from safe local metadata. Keep the optional simulation field accepted and ignored to avoid breaking clients. Remove only the dead helper. Preserve the separate parent rival implementation.

## Risks / Trade-offs

Check both drivers, singleton input, empty results, nested non-finite numbers, unsafe diagnostics, omitted and supplied driver2, schema and generated clients. Roll back via a reviewed revert if integration fails.
