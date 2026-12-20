## Context

The approved safety-car-prior change defines the cluster prior and training split. The release pin contract selects one snapshot for data and weights.

## Goals / Non-Goals

Activate the verified model without modifying the dataset default branch, protected agents or other models.

## Decisions

Compare the four files to a second independent build, publish one commit and verify public downloads. Exercise both serving adapters and the isolated installation job before promotion.

## Risks / Trade-offs

Existing caches must refresh all four files together. Document a clean data root and retain the prior SHA for rollback.
