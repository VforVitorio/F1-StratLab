# Design

## Context

At 90ed81fe the intent head matches all five probability columns. The offline full-set evaluator finds 124 true positives, 11 false positives, 21 misses and 373 true negatives. This is a text diagnostic, not independent evidence for audio. The local 2025 caches contain 592 entries over 24 events. A case-insensitive trimmed exact match linked none to the 529 labelled intent rows. This proves neither independence nor shared provenance. The default sentiment path is absent. Legacy 2023 labels exist but the deployed and evaluator checkpoints differ.

## Goals / Non-Goals

Prevent unreliable radio evidence from triggering unnecessary pit or regulation analysis. Preserve message order, identity, timed delivery, official flags and existing simulation budgets. Exclude #307, retraining and paid inference.

## Decisions

1. Use existing N21 labels and its reconstructed split (370 training, 79 validation, 80 test). The historical test baseline is already known. Do not tune on test rows or claim event independence. Assess silence, noise and known speech on controlled fixtures separately. Check 2025 recordings for coverage and timing only. No new human labels. Do not treat unlabelled clips as negatives.
2. Keep the existing private cache reader compatible with text-only entries. Preserve available segment quality fields, model and status in optional metadata. Represent missing quality as unknown. Do not reuse transient errors as silence or overwrite known good entries. Add a schema version if interpretation changes. Never require a bulk transcription on startup.
3. Apply a common guard before NLP and an alert policy after classification. Keep rejected evidence out of alerts and synthesis without shifting driver attribution. Preserve short calls and legitimate repetition. Evaluate sentiment separately and as an optional input. Neutral sentiment alone must not veto an urgent warning.
4. On the 79 validation rows compare the original rules, eligibility alone and eligibility with minimum predicted intent confidence from 0.30 to 0.95 in steps of 0.05. Require fewer false alerts without losing any previously detected positives. Prefer the lowest equally effective cutoff. The validation sweep is exploratory because the historical test baseline is already known. Do not deploy a numeric cutoff without separate evidence. Freeze the text-only filter for the historical comparison. Count rejected actionable inputs as misses. Report counts, denominators, uncertainty and coverage including abstentions.
5. Check on-arrival transcription and warm replay against driver-specific cutoffs, including a late sender and rewind. Record actual readiness separately from the historical event time. No transcript before eligibility and no backdating a late result.

## Risks / Trade-offs

The deployed sentiment state dict and the N20 evaluator checkpoint are different. The deployed state dict reproduced the N03 ordering on historical validation. Bind the correction to the loaded artifact once. Keep sentiment out of alert selection. Sixty of the 80 N21 test texts overlap the reconstructed sentiment training partition.

Precise short calls can look like noise. Correlated clips or a reused training split inflate precision. Sol investigates data lineage independently from runtime changes. The coordinator verifies the same inputs and outputs. Independent Astra review must challenge the split, silent misses, timing and privacy before promotion.

## Migration Plan

Read old entries, enrich new private writes incrementally and preserve offline fallback. Back up upgraded caches before using older writers. Recover malformed writable files without discarding the original bytes. Prefer usable private text to local non-speech results for the same model. Keep the original lap and enforce any recorded later availability on replay. Legacy entries use the natural delivery clock. Validate candidate settings before enabling them. Restore the previous policy if the comparison fails. Publish aggregate evidence only.

## Open Questions

The 2026-12-28 scope excludes new human labels. Verify the deployed sentiment checkpoint with existing training records. If unverified, report that limitation and keep sentiment informational. A conservative decision to retain current thresholds is valid. Do not claim real 2025 audio accuracy.
