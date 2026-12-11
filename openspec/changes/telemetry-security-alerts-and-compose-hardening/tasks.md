# Tasks

## 1. Refresh the security inventory and tracking

- [x] 1.1 Capture the live Telemetry `main` SHA and all open Code Scanning alerts, grouped by alert ID, rule, package, version, manifest, and severity; verify the inventory count against the completed OSV and CodeQL runs.
- [x] 1.2 Group open OSV alerts by package/version/advisory and lockfile, separate duplicate entries from unique combinations, and flag source-range conflicts for follow-up.
- [x] 1.3 Reopen root issue #224 as a Compose exposure regression, add acceptance criteria for loopback defaults, key-required exposure, and the web proxy, and set its Project item In progress.
- [x] 1.4 Refresh the alert inventory after the full OSV workflow moved to 2.7.1, identify the four new `orjson` advisories, and verify the updated local lockfiles against the same scanner version.

## 2. Restore the Compose exposure boundary

- [x] 2.1 Update both Compose files and auth configuration to distinguish Compose publication from direct Uvicorn binding, parse loopback IPs correctly, and reject keyless non-loopback direct peers if the actual bind overrides `F1_HOST`.
- [x] 2.2 Keep the web application on loopback, reject unknown Nginx Host values, validate API-key characters before template expansion, and forward the key only from server-side Nginx and OpenAPI/MCP clients. Internal clients ignore proxy environment variables and use the direct listener's address family and `F1_PORT`.
- [x] 2.3 Test direct and Compose bind modes, proxy variables, non-default backend ports, API-key formatting, both documented and legacy MCP paths, and authenticated direct, proxied, and generated-tool requests.
- [x] 2.4 Build the final Compose stack and verify web access, `/health`, protected API access, generated MCP data calls, a real no-LLM TCN prediction, key redaction, and loopback host bindings.
- [x] 2.5 Reject keyless direct requests with missing or malformed peer metadata, accept bracketed IPv6 loopback publication, and refresh the generated client's key on each request.
- [x] 2.6 Preserve direct POST initialization on the legacy `/mcp/mcp` alias without requiring clients to follow redirects.

## 3. Fix concrete CodeQL source paths

- [x] 3.1 Apply the existing containment helper to the season Parquet loader and add a regression check that an escaping symlink is rejected before the external file is read.
- [x] 3.2 Sanitize or remove request-controlled log values in comparison, circuit-domination, strategy, and telemetry-service paths; test malicious newline input and confirm useful operation/error categories remain.
- [x] 3.3 Remove raw exception text and traceback logging from the identified telemetry-service fallback while preserving its documented response; verify logs omit a secret-bearing exception marker.
- [x] 3.4 Re-evaluate the remaining CodeQL path alerts against the exact allowlist/containment checks and executed tests; dismiss only individually confirmed false positives with per-alert evidence.
- [x] 3.5 Mask upstream error bodies from OpenAPI-generated MCP tools and verify the public error using a real FastMCP server and client.
- [x] 3.6 Reconcile CodeQL alerts #442 and #443 on the pull request with individual evidence, then verify the CodeQL result on the updated commit.
- [x] 3.7 Use the first successfully processed driver's telemetry as the circuit reference and test the case where an earlier driver fails.
- [x] 3.8 Prevent division by zero when valid telemetry has fewer points than microsectors, and verify one color per adjacent point pair.
- [x] 3.9 Review CodeQL alerts #228, #444, and #445 on Telemetry `main` and dismiss each confirmed containment false positive with per-alert evidence.

## 4. Resolve Python OSV dependencies

- [x] 4.1 Update compatible security patches and minor versions in bounded package groups, regenerate `uv.lock`, and run the affected package and backend tests after each group.
- [x] 4.2 Review FastMCP, `datasets`/`fsspec`/SetFit, LangGraph, `accelerate`, and all PyTorch CPU/CUDA alert groups; make each necessary major or constraint migration separately and verify its actual MCP, embedding, model, and platform-specific consumers.
- [x] 4.3 Reconcile the filelock advisory version-range conflict against its upstream advisory and package history before updating or dismissing the affected alerts.
- [x] 4.4 Run the full Telemetry Python suite on supported Python 3.11 and 3.12 environments, plus Windows CUDA dependency resolution and Linux CPU Docker installation; verify every OSV alert is fixed or individually documented as not affected.
- [x] 4.5 Raise the root LangGraph SDK and LangSmith minimums to compatible releases that use `meteorjson`, regenerate `uv.lock`, and verify the root dependency tree contains no `orjson` distribution.
- [x] 4.6 In a clean root environment, run dependency checks, record only the existing `experta`/`frozendict` and Arcade/Pillow overrides, and exercise the real LangGraph SSE and LangSmith JSON paths with adversarial payloads without calling a model provider.
- [ ] 4.7 Run the full root suite on Python 3.11 and verify a local no-LLM `f1-sim` lap; confirm the fresh Python 3.12 CI install and suite pass.

## 5. Resolve webapp OSV dependencies

- [x] 5.1 Update the affected web dependency groups with Bun as the build lock source and keep `package-lock.json` consistent for the documented npm path.
- [x] 5.2 Run web tests, typecheck, lint, production build, frozen Bun install, and clean npm install; verify the generated assets do not contain the API key.
- [x] 5.3 Keep the Nginx entrypoint at LF across Windows checkouts and verify a real Nginx container starts with the key absent, empty, or valid and rejects an invalid key.

## 6. Verify Telemetry and close its alert inventory

- [x] 6.1 Run the backend and webapp CI suites and CodeQL, OSV, and Gitleaks scans on the integrated Telemetry branch; fix any newly introduced findings.
- [x] 6.2 Merge the Telemetry PR to `main` only after its CI is green; wait for post-merge scans and confirm the open Code Scanning alert count is zero.
- [x] 6.3 Review each remaining alert ID on Telemetry `main`; resolve it by fix or evidence-based dismissal, rerun scans, and confirm the final count remains zero.

## 7. Promote the root integration

- [x] 7.1 Update the root submodule pointer to the verified Telemetry `main` commit, add the Compose changes and this OpenSpec change, and run root CI plus actual Compose/browser verification.
- [x] 7.2 Open the root PR to `dev`, pass its required CI and template checks, and merge it to `dev`.
- [ ] 7.3 Promote `dev` to root `main` with the required promotion template and green CI; verify the root submodule pointer and Compose behavior on the merged commit.
- [x] 7.4 Open and merge the root `orjson` dependency remediation PR to `dev` after its CI and `pr-template-dev` checks pass.
- [ ] 7.5 Promote the root `orjson` dependency remediation to `main` with the promotion template; confirm OSV/CodeQL pass and root Code Scanning has zero open alerts.

## 8. Reconcile security tracking

- [ ] 8.1 Update issue #228 to mark provider configuration, MCP audit middleware, scanner installation, and the E4 exception audit as completed; retain only verified residual logging or dependency work, then close it after its acceptance evidence is on root `main`.
- [ ] 8.2 Close the reopened #224 regression only after the Compose boundary is verified on root `main`; update its Project item and close the security epic/milestone only if all remaining children are complete.
- [ ] 8.3 Set completed Project #2 items to Done and verify the resulting epic and milestone state from GitHub.
