## Why

[Telemetry #41](https://github.com/VforVitorio/F1_Telemetry_Manager/issues/41) asks how a newcomer can choose a session and learn the tools without committing to a run. Today Home launches real sessions and a Chat example sends a message immediately.

## What Changes

- Offer Start and Skip inline on Home. Keep setup optional and save a real selection only on Apply.
- Add Help to replay a six-stop tutorial using local 2025 examples. Welcome and setup sit outside the six stops.
- Keep the current page and drafts intact. Teach lap selection, comparison, model choice, strategy recommendations, race analysis and chat without issuing requests.

## Capabilities

### New Capabilities

- `telemetry-first-use` covers the invitation, applied preferences and isolated tutorial.

### Modified Capabilities

None.

## Impact

Only the Telemetry React webapp and its tests change. The coordinator scopes the work to existing selectors and presentation components. After approval, Sol checks session precedence and warmup ownership separately from preview effects and geometry. No backend, provider contract, new dependency or simulator is needed.
