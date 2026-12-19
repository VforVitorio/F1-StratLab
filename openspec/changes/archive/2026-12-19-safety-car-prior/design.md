## Context

N13 uses just the first retained row of each prior race for the N14 prior (#1199).

## Goals / Non-Goals

N14 artifact preparation and evaluation. No notebook edits or replacement of existing installations.

## Decisions

Use the fraction of earlier races in the same cluster with any positive five-lap label. Keep the 0.15 cold prior, the three-lap prediction target, the published hyperparameters and the existing feature name. Build aligned artifacts in a fresh staging directory. Evaluate on 2025 without fitting on it.

## Risks / Trade-offs

The prior measures positive five-lap windows in labeled races. It cannot count a
deployment missing from the labels. Pool by cluster because individual venues
have at most two prior seasons. Keep the existing feature name for compatibility.

## Reproduction

Run `python -m scripts.rebuild_sc_prior --data-root data --output TEMPORAL/n14-candidate`
against the published v1 bundle in a fresh output directory. The script first
checks that the unchanged model recipe reproduces the published raw predictions.
The candidate uses a 2023 fit to calibrate and select a raw threshold on 2024,
then fits the final estimator on 2023 and 2024. The 2025 labels never enter a fit.

| Season | Races | Cluster 0 | Cluster 1 | Cluster 2 | Cluster 3 |
|---|---:|---:|---:|---:|---:|
| 2023 | 22 | 0.15 | 0.15 | 0.15 | 0.15 |
| 2024 | 18 | 0.6667 | 0.4286 | 0.75 | 0.4 |
| 2025 | 18 | 0.3636 | 0.4615 | 0.7143 | 0.2222 |

On 995 labeled 2025 laps, average precision moved from 0.07229 to 0.08030,
ROC AUC from 0.64109 to 0.66890 and calibrated Brier loss from 0.04265 to
0.04196. The Brier comparison includes the change in calibration. The replay
uses race-wide normalization from N14, so these are offline metrics.

## Deployment

Publish the labeled parquet, estimator, calibrator and feature manifest in
one immutable dataset revision. Keep previous bundles intact. Verify both
serving adapters against the same revision before activating it. The rebuild
does not upload artifacts or replace an existing installation.
