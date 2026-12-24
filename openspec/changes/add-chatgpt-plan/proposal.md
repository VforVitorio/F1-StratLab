## Read first on every resume

Start with the handoff in tasks.md, then read design.md and the delta spec. Check the first unchecked task, current branch and local execution record before writing code. Apply the delegation checkpoint in every phase. This change tracks #1518.

## Why

Local users want to run the same race and chat workflows with an eligible ChatGPT plan. A provider switch must never turn a subscription failure into an API charge.

## What Changes

- Offer one per-user, per-machine ChatGPT connection for Arcade simulations, CLI runs and Telemetry Chat. Keep authorization separate from provider activation. Offer Sign in with ChatGPT through the official open-source OAuth flow with explicit plan consent, local credentials, account-specific models and revocation.
- Adapt strategy, local tools and Telemetry chat to streamed Responses. Preserve current providers, numerical predictions, simulation defaults and the public CLI season boundary.
- Verify eligibility, structured responses and tool use before broad rollout. Fail closed when quota or permissions are missing.

## Capabilities

### New Capabilities

- `chatgpt-plan`: Use the selected ChatGPT account for supported local inference with transparent quota and failure handling.

## Impact

F1 StratLab and its Telemetry submodule share provider selection across entry points, workers and local tools. Keep existing API and LM Studio transports intact. Hosted multi-user service, model retraining, paid benchmarking, prompt optimization and release publication are outside this change.
