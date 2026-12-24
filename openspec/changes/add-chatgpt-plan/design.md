## Context

Read tasks.md on resume. The audited baseline is F1 StratLab b78a5d26 (same tree as dev ca32bd64) with Telemetry dd0886b. Use the existing two checkouts. The host has langchain-openai 1.1.14 and openai 2.29.0. Telemetry has 1.6.1 and 2.54.0 respectively. Verify the locks before assuming these versions still apply.

## Goals / Non-Goals

Support local, user-controlled strategy and chat with explicit plan usage. Preserve API, LM Studio and no-LLM behavior. No general proxy, shared account, paid fallback, silent background use, new training, scoring changes or release.

## Decisions

1. Resolve disabled inference first, then explicit selection, then configuration. Add a distinct chatgpt provider. Carry identity and provider through nested calls and workers. A selected plan must never consult API key fallback paths, even when keys exist. Isolate caches by connection. Keep tokens out of process arguments, browser storage, logs and committed files.
2. Follow [registration](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) and [session management](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions). Use the system browser and loopback, PKCE, state and nonce. Use an issued client ID bound to a verified subject and stable host. Verify signature, issuer, audience, expiry and nonce with a maintained library. Check granted chatgpt.tokens.use.direct separately from identity. Protect local storage, serialize refresh across processes, rotate atomically and revoke on logout. Never borrow another application's credentials.
3. List models for the selected account. Follow [inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) and [preview restrictions](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). Use POST /v1/responses with stream=true, store=false, explicit input, instructions and namespaced local functions. Do not send unsupported temperature, output token limits, system message items or previous_response_id over HTTP. Check current docs before coding.
4. Offline probes on both installations found that forcing Responses alone still emitted incompatible fields. Namespaced tool calls round-tripped with call_id in synthetic streams. LangChain returned partial text after simulated failures, incomplete responses and EOF. Require response.completed and valid schemas before committing a decision, history entry or tool action. Propagate Stop upstream. Distinguish account, permission, rate, quota and local failures. Never retry a charge through another provider.
5. Start with fast N31, then rich N26 to N30 and the local tool loop. Preserve N25 predictions, N26 dropout sampling, routing, FIA citations, 500 Monte Carlo draws and one decision per eligible lap. No unrequested inference during startup, UI mounting or model discovery. Use 2025 replay. Do not modify scripts/run_simulation_cli.py. If its provider choices block a path, use the maintained launcher or report the exact constraint.
6. Telemetry chat uses a separate HTTP client. Preserve its SSE stage, tool_result, token and done events, report JSON, local tools and history isolation. Support images only when eligible. Restrict usage to the authenticated user's local runtime. Do not share the host grant with arbitrary web clients or mount personal credentials into a shared container. Follow [terms](https://openai.com/policies/sign-in-with-chatgpt-terms/).

## Risks / Trade-offs

Account eligibility, supported schemas, tool behavior, parallel limits and quota require a live trial. Separate login and model listing from inference. No paid API credits, automatic purchases or overage. Keep disabled paths offline. On quota errors stop new requests and explain how to manage usage. Roll back by deselecting the provider and revoking the connection.

## Migration Plan

Enable only by explicit selection after offline tests and the account checks in tasks.md. Verify existing installations and clean installs before promotion. Telemetry precedes the parent pointer. No upgrade to current dependency pins without a reproduced need.

## Open Questions

Which models and concurrency levels does the authorized account actually support? Record observations before enabling those choices. Do not assume compatibility from mocked HTTP.

## Phase 1 account boundary

Keep account management isolated from the global provider resolver. Expose a narrow local connection boundary: connections() returns sanitized IDs and authorization state; connect(connection_id=None) performs the official browser OAuth flow; auth_for(connection_id) provides HTTPX authentication only to the fixed OpenAI models and Responses endpoints; sign_out(connection_id) revokes and clears that user's saved tokens. The dedicated account probe uses HTTPX directly. Phase 2 owns provider selection and worker propagation.

Use OpenAI's dynamic public-client registration, loopback callback, PKCE S256, state and nonce. Bind profiles by verified issuer, issued client ID and subject. Validate JWKS signature and OIDC claims. Require the token endpoint's granted chatgpt.tokens.use.direct scope before any model request. Store rotating credentials outside the checkout with user-only access controls. Serialize renew/revoke by connection across processes and replace rotated credentials atomically. Do not send bearer headers across redirects.

For account feasibility, first query the account-specific model list. Then issue one streamed Responses request with store=false, explicit context, strict output format and one namespaced inert function. Consume through the terminal response and reject anything except completed status. If the function call appears, validate its namespace, name, arguments and call ID. The tool result requires a second request, which is not part of this minimal trial unless separately approved within the plan's subscription allowance. No automatic retry to API.

The offline gate replaces only the external OAuth provider with a loopback fixture. Use a disposable RSA key, temporary credential store, fake tokens, fake model catalog and strict block on non-loopback networking. Exercise PKCE, callback replay, wrong state, denied consent, identity changes, expiry, refresh serialization, rotation, logout/revoke and logging redaction. Include a decoy API key and prove that only Bearer plan requests can occur. The real-account step comes after these checks.
## Phase 1.5 visible account review

Serve the existing Telemetry Chat build on the user's loopback interface. The host owns the system browser and OAuth callback. Docker receives no credentials, callback forwarding or mounted account directory. The account window offers no chat proxy. Preview is the default and reads no account. The separate login mode requires independent review and visual confirmation first.

Opening Chat does not connect. Opening ChatGPT plan requests local status only. Keep opaque account references in component memory and show a short suffix. Continue requests prompt=consent for the selected registration. On refusal or verification failure, stop and require a fresh review. Keep credentials and identity claims on the host. Model discovery and inference are outside this dialog and require a verified grant. Inference also requires a separate user action.

## Shared machine connection

The signed-in operating system user owns the connection on this machine. Telemetry Chat hosts account setup now. The grant belongs to F1 StratLab across Chat, Arcade simulation and the maintained CLI. It grants no access to another OS user, remote browser or container. No surface inherits an active provider merely because an account exists.

Phase 2 resolves the selected connection. Phases 3 and 4 carry it through Arcade and CLI strategy execution, including workers. Phase 5 enables Chat inference. Keep each integration marked pending until its verification passes. Enable login only after the offline provider, strategy, Chat and adversarial reviews pass and the user confirms the final screen. Only the user clicks Continue.

## Cross-surface activation order

Use the maintained CLI launcher and the Arcade viewer with the same explicit account reference and account-visible model slug. Propagate only non-secret references to workers. Bind nested tools and caches to the same selection. A missing selection, invalid catalog entry, interrupted response or quota failure stops the plan path. Never try an API client or a local model as recovery. Keep existing API, LM Studio and no-LLM behavior independent.

Exercise the real entry points against fixtures before any user login. Telemetry runs plan inference only on the trusted local host, including nested tool calls. The browser never supplies credentials. Keep hosted and Docker clients outside this trust boundary. After each surface passes offline acceptance, distinguish integration readiness from a verified live grant and from actual account-specific model eligibility.
