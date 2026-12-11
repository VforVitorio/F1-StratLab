# Spec Delta

## Purpose

Ensures operational logs retain useful diagnostics without allowing request-controlled content, prompts, credentials, or raw exception details to forge log records or disclose sensitive data.

## ADDED Requirements

### Requirement: Request-controlled log fields remain single-line and bounded
Telemetry logs SHALL canonicalize, escape, or omit request-controlled values before recording them, and SHALL keep each event bounded to one log record.

#### Scenario: Request contains line breaks or control characters
- **WHEN** a request field containing line breaks or control characters reaches a diagnostic log
- **THEN** the log remains one bounded record and does not contain injected log lines

### Requirement: Raw exceptions are not copied into routine logs
Routine request and service logs SHALL record a safe error category instead of raw exception text, traceback payloads, or local filesystem paths when those details can contain request or environment data.

#### Scenario: A data loader fails on a request path
- **WHEN** a request-driven data load raises an exception
- **THEN** the response preserves its documented fallback and the log retains the operation and safe error category without raw exception content

### Requirement: Provider secrets and model content stay out of routine logs
Routine provider diagnostics SHALL NOT log API keys, prompts, completion bodies, or unredacted provider error bodies.

#### Scenario: Provider returns an error containing sensitive text
- **WHEN** a provider failure includes a key, prompt fragment, or response body
- **THEN** the user receives the documented safe error and routine logs contain none of that sensitive text

### Requirement: Generated MCP errors hide upstream details
The OpenAPI-generated FastMCP server SHALL mask upstream exception details from MCP callers while retaining the safe tool name and error category.

#### Scenario: Generated tool receives an upstream HTTP error
- **WHEN** an internal API request returns an error body containing sensitive details
- **THEN** the MCP caller receives a safe tool error without the upstream body

### Requirement: Partial telemetry remains available
The circuit-domination service SHALL continue using drivers whose telemetry was processed successfully when another requested driver's telemetry fails. It SHALL choose the circuit reference from a driver with valid telemetry.

#### Scenario: An early driver fails and a later driver succeeds
- **WHEN** telemetry processing fails for the first requested driver but succeeds for a later driver
- **THEN** the service returns circuit data based on a successful driver instead of failing the request

### Requirement: Short telemetry samples do not break circuit aggregation
The circuit-domination service SHALL handle valid telemetry with fewer points than configured microsectors without dividing by zero. It SHALL return one color for each adjacent point pair.

#### Scenario: Valid telemetry has fewer points than microsectors
- **WHEN** a successful driver's lap has 24 valid points and the service uses 25 microsectors
- **THEN** the service returns circuit data with 23 segment colors

### Requirement: Valid driver telemetry survives an individual processing failure
The circuit-domination service SHALL continue using drivers whose telemetry was processed successfully when another requested driver's telemetry fails. It SHALL choose the circuit reference from a driver with valid telemetry.

#### Scenario: An early driver fails and a later driver succeeds
- **WHEN** telemetry processing fails for the first requested driver but succeeds for a later driver
- **THEN** the service returns circuit data based on a successful driver instead of failing the request
