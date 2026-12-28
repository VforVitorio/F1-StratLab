# Radio alert reliability

The text filter removed a false alert in a controlled noise test. It left all 80 historical test texts eligible. On those texts, N29 still missed 12 of 22 actionable messages. The filter cannot recover a genuine warning that the intent model misclassifies.

## Historical text check

The N21 notebook split the 529 labelled texts by numeric intent with seed 42, then split the 30% remainder equally with the same seed. The reconstructed 370 training, 79 validation and 80 test rows reproduce the recorded test weighted F1 of 0.5934 across five classes. The binary alert task counts PROBLEM and WARNING as positive.

| Selection | True alerts | False alerts | Misses | True negatives | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| All texts including training | 124 | 11 | 21 | 373 | 91.9% | 85.5% | 88.6% |
| Validation | 12 | 6 | 9 | 52 | 66.7% | 57.1% | 61.5% |
| Historical test before filtering | 10 | 5 | 12 | 53 | 66.7% | 45.5% | 54.1% |
| Historical test after filtering | 10 | 5 | 12 | 53 | 66.7% | 45.5% | 54.1% |

Validation coverage was 79/79. A confidence floor from 0.30 to 0.95 in increments of 0.05 never reduced false alerts without losing true alerts. At 0.95, false alerts fell from six to three and true alerts from twelve to nine. No numeric cutoff was enabled.

The historical baseline was already known. One missed positive changes test recall by 4.5 percentage points. The CSV lacks recording and event identifiers. The training augmentation manifest was unavailable. These results cannot establish performance on unseen races.

## Sentiment

The deployed N03 state dictionary uses positive, neutral and negative column order. On the reconstructed 79 validation rows, that mapping gave 68 correct labels and macro F1 of 0.788, versus 52 and 0.329 with the previous polarity. Only the verified weights use the corrected default. The separate N20 evaluation checkpoint has different weights. Sixty of the 80 intent test texts also appear in the reconstructed sentiment training partition. Sentiment remains informational.

## Controlled audio and replay

Local Whisper tiny returned the same text before and after the cache change for six synthetic speech clips, digital silence and generated noise. All six speech clips retained the three available segment quality fields. Four warm reads in a separate CPU probe performed no transcription.

The routing check combined those eight outputs with blank text, a noise marker and a repeated noise artifact. Both fast and provider-free paths retained two of three intended alerts and missed one. False alerts fell from one to zero. Six of eleven inputs remained eligible. An official red flag and a tyre warning still activated their respective specialists without usable speech.

Across 24 cached 2025 events, the CLI clock delivered 590 of 592 rows during the evaluated laps. Two were due after the last featured lap in Montreal. The featured data ended at lap 66. Extending the scheduling check to the complete raw timing horizon delivered all 592. The Norris playback clock delivered 587, with five lacking an eligible cutoff. One delivered entry on each path lacked usable text. Reverse traversal reproduced each lap's messages. These are delivery counts only. There are no independent listening labels for the 2025 recordings.
