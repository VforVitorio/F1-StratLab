# Proposal
## Why
A new install needs the selected race and strategy resources before it can simulate. Cached audio alone does not establish that the transcript cache exists.
## What Changes
Share data preparation across the wizard, Arcade and backend. Reuse private historical transcripts across installations and preserve local transcription.
## Capabilities
### New Capabilities
- `strategy-first-run` covers the cache, calendar, replay radio and warmup route.
### Modified Capabilities
None.
## Impact
The backend consumes the parent package. Keep the current season boundary, standalone PMV and inference policy.
