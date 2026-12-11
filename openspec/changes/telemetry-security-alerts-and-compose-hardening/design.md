# Design

## Context

The Telemetry `main` baseline is `c0e9bea379b0e1057d3b686ec647800a21c63a17`. GitHub reported 260 open Code Scanning alerts at the start, 221 from OSV and 39 from CodeQL. Six path alerts were dismissed individually as false positives, leaving 254 open. After the full OSV workflow moved to 2.7.1, its 11 December scan surfaced four additional advisories for `orjson` 3.12.0. The count rose to 258, 225 OSV and 33 CodeQL. The local lock resolves `langsmith` 0.16.12 with `meteorjson` 3.13.0 and no `orjson`; OSV Scanner 2.7.1 reported no local findings. PR #246 then merged at `9f960b6673e7ba29adefa08366584d0b8c992486`. Post-merge CI, CodeQL, Gitleaks and OSV checks passed. Three remaining CodeQL path alerts were reviewed and dismissed individually with evidence. Telemetry `main` now has zero open Code Scanning alerts. The root integration then reached `main` at `0b365eb3887e60e557c2af268ad4743974593e5b`; its OSV run found three advisories for root `orjson` 3.11.7, pulled by `langgraph-sdk` 0.4.11 and `langsmith` 0.8.18. Neither `orjson` 3.13.0 nor older versions are a fix. The corresponding telemetry packages already use `langgraph-sdk` 0.4.16, `langsmith` 0.16.12, and `meteorjson` 3.13.0, with no `orjson` in that lockfile. The baseline Compose files published backend and web ports without explicit host IPs, while Uvicorn listened on all interfaces. The root integration now sets loopback publication, an explicit Compose-mode marker, and a direct-bind guard.

The API can run without a key for local development. The browser application calls the API through Nginx on a private Compose network. Direct backend publication and browser proxying must therefore be handled separately. The web application has no user-authentication flow and must stay local.

Issue #228 is partly implemented already. Provider URL configuration and provider error redaction have tests. FastMCP audit middleware records content-free call events. CodeQL's remaining log findings include request values and exception text. Seven path findings have existing allowlist and containment controls with tests. The season Parquet loader is the identified path that does not use containment.

## Goals / Non-Goals

**Goals:**

- Bind Compose host ports for the API and web application to loopback by default.
- Require an API key before publishing the backend on a non-loopback host address.
- Preserve the local web UI when an API key is configured without placing the key in browser code or responses.
- Contain the season Parquet read under the configured data root.
- Remove or safely encode the remaining request-controlled log values and raw exception details.
- Resolve every open Code Scanning alert on Telemetry `main` through a verified fix or a per-alert evidence-based dismissal.
- Complete the remaining substantiated work in #228 and track the Compose regression against #224.

**Non-Goals:**

- Add a user identity system, public authentication portal, or remotely exposed web UI.
- Add another scanner or a new general-purpose audit/logging framework.
- Change strategy, telemetry, chat, or model behavior beyond preserving existing error responses and safe fallbacks.
- Upgrade the Python runtime or alter supported Python 3.11 and 3.12 environments.

## Decisions

### Keep the listener internal and govern host publication separately

The backend must listen on `0.0.0.0` inside the Compose network so the web container can reach it. Introduce `F1_COMPOSE=true` as the explicit mode marker and use `F1_PUBLISH_HOST` only in that mode. Default it to `127.0.0.1` and use the same value in the startup guard and Compose port mapping. Direct runs always use `F1_HOST`, even if a stale Compose publish value is loaded from dotenv. A non-loopback Compose publish or direct bind requires `F1_API_KEY`. Parse IP literals with Python's `ipaddress` module instead of a textual `127.` prefix.

The web application port remains bound to `127.0.0.1`. Nginx accepts only `localhost` and `127.0.0.1` Host values before attaching the backend key, and its startup rejects key characters that could alter the rendered configuration. Treat local host processes and services on the private Compose network as trusted. The root and Telemetry Compose files must use the same policy.

In direct mode without a key, protected requests pass only when ASGI supplies a parseable loopback peer address. Missing or malformed peer metadata is denied. Parse bracketed IPv6 loopback values such as `[::1]` as IP literals. The generated OpenAPI client reads the current API key on each request so it stays in step with the middleware if the process key changes.

### Inject an optional API key only in server-side HTTP clients

When `F1_API_KEY` is configured, Nginx forwards it to the backend from a server-side rendered configuration, and the generated OpenAPI MCP client includes it on internal backend requests. Internal HTTP clients ignore proxy environment variables and target the direct listener's address family and `F1_PORT`; Compose always uses the private IPv4 loopback endpoint. The value is not added to the SPA bundle, browser storage, tool arguments, request response, or logs. Rendering occurs when the web container starts so the key is not baked into a build artifact. The Compose environment passes only this named secret to the web container rather than the entire `.env` file.

The external FastMCP endpoint is available at `/mcp`, matching the operator documentation. Keep `/mcp/mcp` as a compatibility alias for existing clients. Rewrite its initialization POST directly to the canonical route so clients that do not follow redirects continue to work.

### Reuse existing path containment

The season Parquet loader will resolve its fixed filename through the existing containment helper before opening it. GP and radio paths keep their allowlist and resolve each component under the configured data root. The radio catalogue also checks each child path before following it as a directory. Existing CodeQL path alerts are dismissed only after verifying the exact source-to-sink path and linking the relevant control and test; confirmed missing guards are fixed instead.

### Narrow diagnostics instead of adding a logging framework

At each confirmed CodeQL source, log the canonical GP/session where available, safe error category, and operation. Do not copy raw user strings or exception text into multi-line log records. Preserve the current public error envelope and intentional fallbacks. The OpenAPI-generated FastMCP server masks upstream exception details from MCP callers. E2 audit behavior remains as implemented.

Microsector aggregation must also handle fewer telemetry points than configured sectors. Use at least one point per sector so short valid laps do not divide by zero, and return one color for each adjacent point pair.

If processing fails for one requested driver, continue with the other drivers. When at least one driver has valid telemetry, use the first successful driver's coordinates as the circuit reference so an earlier failure does not turn partial data into an HTTP 500.

The E4 audit found 57 broad `Exception` handlers and no bare `except` or `BaseException` handlers. It removed the overly broad fastest-lap catch, logs safe exception classes at MCP and telemetry boundaries, and identifies a failed driver only when its label is a short alphanumeric code. No-lap diagnostics now record a count rather than raw request values, and invalid lap rows record only the field type. The AST inventory now has 56 broad handlers. The remaining catches belong to provider boundaries, optional-data fallbacks, and stream cleanup; they propagate or log an error category and preserve a safe result.

### Update dependencies in bounded groups

Use the manifest's supported version ranges and the corresponding lockfile generator. Group patches and compatible minor updates first. Keep major or interface-changing migrations, including FastMCP, `datasets`, and PyTorch, isolated until their actual backend, MCP, embedding, and Windows/Linux consumers pass. Resolve duplicated lockfile findings once per package/version/advisory, but verify every alert instance before dismissing it. Where upstream advisory ranges conflict, use the package's primary advisory and recorded affected versions before deciding.

Telemetry's December 2026 OSV database reported four advisories against `orjson` 3.12.0. Upgrade the locked LangSmith consumer to a release without `orjson`, then verify metadata, clean installs, backend tests, and the real MCP path. Keep the supported Python range unchanged.

The root `uv.lock` separately resolved `orjson` 3.11.7 through `langgraph-sdk` 0.4.11 and `langsmith` 0.8.18. The root source does not import `orjson` directly. Update the published root minimums to `langgraph-sdk>=0.4.16,<0.5.0` and `langsmith>=0.16.12,<1.0.0`, matching the compatible releases already resolved in Telemetry. Those releases depend on `meteorjson` 3.13.0 and no longer require vulnerable `orjson`. Verify the installed dependency tree and exercise LangGraph SSE decoding and LangSmith JSON deserialization with adversarial input. Do not add an import-hook shim or `exclude-dependencies` when compatible parent releases eliminate the dependency directly. `meteorjson` is a temporary security-maintained fork through 2027-05-31; plan a later migration to the standard `json` module or `jiter`.

For `filelock`, the CVE import listed 3.32.6 while the upstream GHSA describes the affected range as `<4.3.0` and identifies 4.2.12 as the confirmed affected release. The lock now uses 4.5.0, above the upstream fix, and the final OSV scan reports no filelock findings.

## Risks / Trade-offs

- **Risk**: A Compose port change can break local browser-to-backend calls. **Mitigation**: Keep container-to-container routing on the private Compose network and verify the full local browser proxy with no key and with a configured key.
- **Risk**: Nginx environment substitution could expose a key in browser assets or logs. **Mitigation**: Substitute only the server-side header in the runtime Nginx configuration and inspect the built asset tree and response bodies for the secret marker.
- **Risk**: A Windows checkout can give the Nginx startup script CRLF line endings, or omit the optional key from its environment. **Mitigation**: Pin the script to LF, normalize it in the image, and test startup with the key absent, empty, valid, and invalid.
- **Risk**: Broad dependency updates can change runtime behavior. **Mitigation**: Batch by package family, inspect API changes, run affected consumer tests and real application paths, and split major migrations.
- **Risk**: `meteorjson` is a temporary fork with a published maintenance end date. **Mitigation**: Use only the compatible versions needed to remove vulnerable `orjson`, validate downstream callers, and schedule migration off the fork before 2027-05-31.
- **Risk**: Dismissing a CodeQL or OSV alert can conceal a real issue. **Mitigation**: Require a written per-alert reason, source reference, and exact invariant or version evidence. Never dismiss by rule family or bulk count.

## Migration Plan

1. Establish the exact alert inventory from the current Telemetry `main` SHA and group alerts by tool, rule, package, version, and lockfile.
2. Implement the Compose exposure policy, local Nginx key forwarding, safe logging, and season-path containment.
3. Resolve OSV groups with compatible updates. Handle major dependency migrations in their own verified batches.
4. Re-run CodeQL and OSV on the integrated Telemetry branch. Fix remaining findings or dismiss only individually verified false positives.
5. Merge Telemetry changes to Telemetry `main`, confirm zero open alerts, and update the root submodule pointer and Compose files on the root `dev` branch.
6. Run root integration and Docker Compose checks, promote to root `main` with green CI, then update #228, the regression tracking for #224, and Project #2.

Rollback restores the prior lockfiles, Compose configuration, and submodule pointer. A rollback must not restore an unauthenticated non-loopback port publication.
