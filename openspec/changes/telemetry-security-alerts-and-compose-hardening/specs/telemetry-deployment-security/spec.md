# Spec Delta

## Purpose

Defines safe local and explicitly authenticated network exposure for the Telemetry API and web application when started through either repository's Compose configuration.

## ADDED Requirements

### Requirement: Compose defaults restrict host access
The default Compose configuration SHALL publish the API and web application only on host loopback while preserving service-to-service communication inside the private Compose network.

#### Scenario: Local stack runs without an API key
- **WHEN** an operator starts the default Compose stack without `F1_API_KEY`
- **THEN** the API and web application host ports bind to loopback and the browser application can still use the backend

### Requirement: Non-loopback API exposure requires authentication
A non-loopback API publish address SHALL require a non-empty API key before protected endpoints can serve requests.

#### Scenario: Non-loopback publish is configured without a key
- **WHEN** the API publish address is non-loopback and no API key is configured
- **THEN** the stack fails closed before it serves protected requests

#### Scenario: Non-loopback publish is configured with a key
- **WHEN** the API publish address is non-loopback and a key is configured
- **THEN** direct protected API requests without the key are rejected and requests with the key are accepted

### Requirement: Compose web access remains local
The Compose web application SHALL publish its host port only on loopback. When an API key is configured, the server-side web proxy SHALL attach it to backend requests without exposing the value to the browser.

#### Scenario: Local browser request uses the authenticated backend
- **WHEN** the API key is configured and the browser calls an API route through the loopback web application
- **THEN** the backend receives the required key and the browser never receives the key value

#### Scenario: Compose web application runs with an exposed API
- **WHEN** the API publish host is non-loopback and a key is configured
- **THEN** the web application remains loopback-only and its local proxy sends the key server-side to the backend

### Requirement: Internal tool requests preserve API authentication
When an API key is configured, internal HTTP requests made by generated MCP tools SHALL include that key without exposing it in tool arguments or results.

#### Scenario: Chat dispatches a generated backend tool with a key configured
- **WHEN** an authenticated chat session dispatches an OpenAPI-generated MCP tool
- **THEN** the internal backend request succeeds with the configured key and the tool result reaches the chat without containing the key

#### Scenario: The API key changes while the process remains running
- **WHEN** the process key changes between generated-tool requests
- **THEN** each internal request uses the current key rather than a stale value

### Requirement: Internal credentials bypass environment proxies
Internal OpenAPI/MCP clients SHALL use the backend listener's configured address family and port and SHALL NOT send the API key through HTTP proxy settings inherited from the process environment.

#### Scenario: Proxy variables are configured
- **WHEN** a generated MCP tool makes an internal request while `HTTP_PROXY` is set
- **THEN** it reaches the configured local backend port directly with the API key

### Requirement: Direct and Compose bind policies remain distinct
A direct Uvicorn process SHALL use `F1_HOST` for its startup exposure check. Only a process explicitly marked as Compose SHALL use `F1_PUBLISH_HOST` for that check. Loopback classification SHALL use parsed IP addresses rather than a textual prefix.

#### Scenario: Direct bind has a stale Compose publish setting
- **WHEN** a direct process binds a non-loopback `F1_HOST` and inherits `F1_PUBLISH_HOST=127.0.0.1`
- **THEN** startup still requires `F1_API_KEY`

#### Scenario: Direct bind is broader than its environment declaration
- **WHEN** a keyless direct process receives a protected request from a non-loopback peer
- **THEN** the middleware rejects the request even if the actual Uvicorn bind differs from `F1_HOST`, while loopback clients retain local development access

#### Scenario: Direct peer metadata is missing or malformed
- **WHEN** a keyless direct process receives a protected request without a parseable peer IP
- **THEN** the middleware rejects the request

#### Scenario: Compose publishes to bracketed IPv6 loopback
- **WHEN** Compose sets `F1_PUBLISH_HOST=[::1]` without an API key
- **THEN** the startup guard accepts the publish address as loopback

### Requirement: Nginx forwards credentials only for local Host values
The web proxy SHALL reject Host values other than `localhost` and `127.0.0.1` before adding `F1_API_KEY` to a backend request. The key SHALL use characters safe for the rendered Nginx header configuration.

#### Scenario: Request uses an unapproved Host value
- **WHEN** a request reaches the Nginx listener with any other Host value
- **THEN** Nginx rejects it without forwarding the API key

### Requirement: MCP documentation matches the mounted endpoint
The external FastMCP server SHALL accept the documented `/mcp` path and SHALL continue accepting `/mcp/mcp` for clients using the existing path.

#### Scenario: Client connects at either MCP path
- **WHEN** an authenticated client initializes Streamable HTTP at `/mcp` or `/mcp/mcp`
- **THEN** both paths reach the same tool server

#### Scenario: Legacy initialization does not redirect
- **WHEN** an authenticated client initializes Streamable HTTP with a POST to `/mcp/mcp` and does not follow redirects
- **THEN** the alias initializes the same tool server directly

### Requirement: Web image starts without an optional API key
The web image SHALL render its Nginx configuration when `F1_API_KEY` is absent or empty. It SHALL reject values containing characters unsafe for the rendered header.

#### Scenario: API key is absent or empty
- **WHEN** the web image starts without `F1_API_KEY` or with an empty value
- **THEN** Nginx starts and serves the local application

#### Scenario: API key contains unsafe characters
- **WHEN** the web image starts with a key containing whitespace or template syntax
- **THEN** startup stops before Nginx renders the proxy configuration
