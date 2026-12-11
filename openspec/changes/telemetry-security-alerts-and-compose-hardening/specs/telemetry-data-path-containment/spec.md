# Spec Delta

## Purpose

Keeps telemetry file reads within the configured data root, including when a data entry is a symbolic link or junction that resolves outside that root.

## ADDED Requirements

### Requirement: Season data reads stay within the configured root
The telemetry service SHALL resolve and validate season-data paths under the configured data root before opening them, and SHALL reject links that escape that root.

#### Scenario: Season Parquet file is contained
- **WHEN** a valid season Parquet file resolves beneath the configured data root
- **THEN** the telemetry API reads it and returns the documented season data

#### Scenario: Season Parquet link escapes the root
- **WHEN** the season Parquet path resolves through a symbolic link or junction outside the configured data root
- **THEN** the service rejects the read before opening the external target and preserves its documented safe response
