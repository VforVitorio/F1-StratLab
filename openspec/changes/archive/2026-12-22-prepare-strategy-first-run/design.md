# Design
## Context
Use the existing pinned dataset, season calendar and shared strategy warmup.
## Goals / Non-Goals
Support clean and cached installs. Preserve the 2025 strategy boundary and avoid paid calls. Live integration is future work.
## Decisions
Use the parent get_data_root and ensure_strategy_data(year, gp_name, show_progress=True) returning a race directory. Resolve explicit overrides consistently, including relative paths. Reuse prepared assets, validate race selection before downloads and use per-race cached transcripts. Keep model work off the HTTP event loop. Missing radio is optional.
## Risks / Trade-offs
Never expose future messages. Check local overrides and existing audio independently. Limit expensive HTTP requests and keep internal details private.

The owner excluded public redistribution of team radio. Keep transcripts private. F1_STRAT_TRANSCRIPTS_ROOT points to a read-only cache containing year and race folders. The data root holds writable local entries. In on-arrival mode, transcribe missing messages only for the requested lap. Live transport is out of scope.

FastF1 3.7 received HTTP 401 from the timing archive for Melbourne and 404 from its mirror. Use 3.9.2 for native account support. The application does not handle credentials. Preserve cached replay support and report an unavailable timing feed separately from missing strategy data.

The recording uses the sender's lap. The pinned Melbourne lap table lacks UTC lap starts. Use the sender's finish as a conservative availability bound, the earliest lap finish as the shared CLI cutoff and the selected driver's lap start in Arcade. An ambiguous sender timing is withheld. Race control follows its existing independent policy.

## Verification

A freshly installed Python 3.11 wheel listed all 24 rounds and prepared Melbourne from an empty custom root. The pinned Hub snapshot supplied 160 files (5.79 GB). Selecting Yas Island then fetched only that race and completed the same offline lap on repeat. A separate empty HTTP cache took 185.3 s on first preparation. Repeat preparation reused the four agents without another snapshot request. The subsequent Melbourne lap 20 stream returned STAY_OUT.

The private inventory matched all 592 recording identities, including 143 missing audio paths. One clip was unintelligible. This verifies coverage, not transcription accuracy. Local Whisper processed two successive laps on demand. No audio or transcript files are part of the change.

The official archive rejected anonymous telemetry access. With a trusted local FastF1 session, Arcade rebuilt Melbourne for 20 drivers and 154,173 frames and reused the replay. Both PITWALL pages rendered lap 7. A live authenticated download remains unverified.

An independent projection lookup still falls back to 20 seconds outside the checkout. Track it separately in #1492.
