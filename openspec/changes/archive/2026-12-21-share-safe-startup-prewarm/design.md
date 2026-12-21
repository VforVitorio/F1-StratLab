# Design

## Context

On Melbourne 2025, reading the radio files took 7 to 22 ms. A prototype that overlapped those reads with model loading showed no reliable end-to-end benefit. Preparing 22,760 season rows took over a second.

## Goals / Non-Goals

Keep one connector in charge of inference, provider state and publication. Leave the protected standalone runner and the strategy algorithms unchanged.

## Decisions

Arcade checks for the season file and race directory and creates the replay engine before announcing the run. One bounded worker reads and augments a private season frame. The connector imports the inference engine and warms local models. The worker never touches Torch, the provider, Whisper or the render loop. The connector joins it before using the frame.

Both consumers call the same model loader. Offline inference owns separate tire and situation instances. Loading the rich instances there duplicates work. The CLI warms NLP inside its terminal redirection. Arcade loads NLP when it receives text. Provider graphs and Qdrant stay lazy.

The radio loader keeps local tables and cached transcripts after an audio download failure. It skips new transcription in that case to avoid caching empty results for missing audio.

## Risks / Trade-offs

A failed season read reaches the connector error handler. If a thread cannot start, the connector runs both stages sequentially. In-flight model loads and individual audio clips finish before cancellation takes effect. Completed transcripts are saved.

## Local verification

Melbourne 2025, Norris, lap 6, manual activation, offline, with cached transcripts. Each process ran twice. The clock starts at connector launch and ends after the one-lap replay finishes. The control used the same models and ran season loading and model preparation sequentially. The run order was serial, parallel, parallel, serial, serial, parallel.

| Path | Fresh process (s) | Repeat in process (s) | Peak working set (MiB) | Peak CUDA reserved (MiB) |
| --- | --- | --- | --- | --- |
| Serial | 16.907, 15.825, 17.060 | 3.458, 1.398, 1.305 | 2352 to 2358 | 3654 |
| Parallel | 16.190, 14.007, 39.057 | 1.394, 1.220, 2.039 | 2350 to 2357 | 3654 |

Cold season reads overlapped model loading by 1.46 to 1.71 seconds. The 39.057 s run finished both stages by 5.79 s. The sample is too variable to predict a total startup saving. All twelve results matched the original connector on action and scores (STAY_OUT 0.106, PIT_NOW -4.844).

The hidden Arcade event loop processed 93 scheduled checks before the first recommendation. Both PITWALL pages rendered Norris in Chromium. Escape stopped the connector, companion and stream. The modular CLI also completed lap 20 with 14 radio rows and 90 race control messages. Provider probes used intercepted transports. Native WebView chrome and live model responses were outside this check.
