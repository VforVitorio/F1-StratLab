## ADDED Requirements

### Requirement: Strategy model selection by role
The application SHALL allow separate visible models and reasoning effort for specialists and the orchestrator on one authorized account.

#### Scenario: Role overrides
- **WHEN** a user configures separate specialist and orchestrator preferences
- **THEN** each request uses its role's model and effort, with no silent model or billing fallback

#### Scenario: Single model
- **WHEN** the user chooses one model with default reasoning
- **THEN** both roles use that model and omit the effort parameter

### Requirement: Explicit plan authorization
The application SHALL isolate user-controlled ChatGPT plan access from API billing, other accounts and disabled inference.

#### Scenario: Consent is missing or revoked
- **WHEN** a signed-in user lacks direct plan permission or the session is revoked
- **THEN** the application refuses plan inference without using an API key or another session

#### Scenario: Disabled inference
- **WHEN** no-LLM mode is active
- **THEN** no login, model request, warmup inference or provider client is started

#### Scenario: Authorized selection
- **WHEN** the user grants access and selects a listed model
- **THEN** the local client uses the verified connection across nested calls and serializes token renewal without exposing credentials

### Requirement: Verified strategy and chat results
The selected plan SHALL use compatible streamed Responses and validate completion before accepting output.

#### Scenario: Successful race decision
- **WHEN** an eligible lap runs with the selected plan
- **THEN** the existing specialist routing and 500 default Monte Carlo draws produce one decision with the existing schema

#### Scenario: Local chat tool
- **WHEN** a chat turn invokes a permitted local tool
- **THEN** its result retains the call identifier and selected account through the final answer without repeating the action

#### Scenario: Interrupted or exhausted stream
- **WHEN** a stream ends before response.completed, reports a quota failure or is cancelled
- **THEN** the application signals the interruption without committing partial output or falling back to paid inference

### Requirement: Existing provider compatibility
API key and LM Studio users SHALL retain their existing launch and inference paths.

#### Scenario: Explicit alternative
- **WHEN** the user chooses an existing provider
- **THEN** the application needs no ChatGPT authorization and preserves current strategy and chat contracts

### Requirement: Visible account review before login
Telemetry Chat SHALL offer an accessible account review dialog before the local host opens OAuth. The browser SHALL receive only sanitized account references and permission state.

#### Scenario: Preview before sign-in
- **WHEN** the user opens the review in preview mode
- **THEN** the app explains plan usage with sign-in disabled and performs no credential access, OAuth, model discovery or inference

#### Scenario: Explicit permission review
- **WHEN** the user continues with a selected local registration after preview approval
- **THEN** the host requests prompt=consent with its saved issued client ID in the system browser and keeps the callback on loopback

#### Scenario: Refusal or unavailable host
- **WHEN** consent is declined or the local host cannot verify access
- **THEN** the dialog reports the outcome and starts no inference, model lookup or billing fallback

#### Scenario: Permission granted
- **WHEN** the verified account grants plan access
- **THEN** the dialog shows its local reference and grant state without changing provider or starting inference

### Requirement: Shared local connection across simulation and chat
F1 StratLab SHALL use one selected connection per local user and machine across Chat, Arcade simulation and CLI when the user explicitly selects the plan on an integrated surface.

#### Scenario: Account setup precedes integration
- **WHEN** a user reviews permissions before the provider phases pass
- **THEN** Chat shows account setup only, Arcade simulation and CLI show integration pending, and signing in leaves every provider unchanged

#### Scenario: Reuse after integration
- **WHEN** the same user selects the same authorized connection for an enabled Arcade simulation, CLI run or Chat request
- **THEN** the surface uses that connection without copying credentials, changing another surface's provider or falling back to API billing

#### Scenario: Consent recovery
- **WHEN** a temporary verification failure leaves a pending grant
- **THEN** an explicit retry requests fresh consent for the same registration even after expiry, preserves revocability and never activates the unverified grant

#### Scenario: Local persistence and remote revocation both fail
- **WHEN** the host cannot save a grant or confirm its revocation
- **THEN** the dialog directs the user to disconnect F1 StratLab in ChatGPT Settings and exposes no credential details

#### Scenario: Explicit simulation selection
- **WHEN** a CLI or Arcade user starts a fast or rich simulation with the plan
- **THEN** workers, specialists and nested tools use only the selected account and listed model, and a missing grant, interrupted response or exhausted quota cannot trigger API billing

#### Scenario: Explicit Chat selection
- **WHEN** the local user submits a Chat turn or requests a report with the plan
- **THEN** the same selected connection governs the stream and nested tools, history stays isolated and cancellation stops further model requests

#### Scenario: Final review
- **WHEN** all three surfaces pass offline acceptance
- **THEN** the dialog shows integration readiness separately from the account grant, and sign-in still requires a personal user action
