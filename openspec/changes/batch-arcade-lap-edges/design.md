# Arcade cold loading

## Context

Work in src/arcade/data.py, src/arcade/prepare.py and tests/surfaces. Earlier profiling on Windows with 2025 sessions is a lead. Reproduce the baseline on the current revision before deciding.

## Goals / Non-Goals

Build lap boundaries once per eligible driver and preserve the original replay. Preserve public interfaces, installation and the 2025 evaluation environment. Exclude Rival Agent and 2026 adaptation.

## Decisions

1. Sol measurement owns the reference. Use one harness and a fixed FastF1 snapshot for 2025 rounds 23, 1 and 3. An isolated Arcade-cache miss is cold only for Arcade. Do not claim the OS or FastF1 disk cache is cold. Record at least three serial cold runs per circuit, then a warm hit. Record copied and original snapshot hashes, sizes and modification times before and after. Capture the 12 per-driver arrays before timeline construction and resampling, including order and duplicate multiplicity, plus all 14 final channels, metadata, wall time, process CPU and peak RSS.
2. Sol candidate owns the proposed alternative. Check the original dtypes of LapStartTime and Time independently before combining them. Mixed timedelta resolutions can overflow silently during conversion even when the converted result looks ordered. Merge unique valid lap boundaries once per driver at original frequency, then select inclusive sorted windows. Preserve every original row, its order and multiplicity, and only the active lap boundaries. A final replay match alone is insufficient if raw rows differ. Keep the existing per-lap path for overlapping, zero-width, duplicate-index, mixed-resolution, invalid or otherwise ambiguous windows unless exact raw parity is demonstrated.
3. A separate Sol verifier challenges the candidate against the reference. Compare each of the 12 pre-resampling arrays and all 14 final channels for every driver by dtype, shape and exact bytes, plus all metadata. Exercise shared and duplicate boundary times, zero-width laps, overlap, gaps, red flags, retirements, missing channels, ties, NaT, invalid times, and both LapStartTime and Time individually set to timedelta64[ms] while the other remains timedelta64[ns]. Launch Arcade offline and inspect Qatar playback, seek and lap changes.

## Risks / Trade-offs

Use the same harness and host for at least three alternating reference/candidate pairs per circuit. Report every sample, paired differences and spread. If the sign changes or variance is comparable to the improvement, expand the sample. Reject any raw or final output drift or repeatable warm regression. Keep cache version unchanged when the exact data is unchanged.

GPT-6.3 Astra high reviews the evidence independently. If the candidate fails, isolate its diff and return to the measured reference before retrying. Keep unrelated work and original input snapshots intact.
