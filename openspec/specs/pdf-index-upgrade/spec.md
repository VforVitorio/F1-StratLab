# pdf-index-upgrade Specification

## Purpose
Keep incremental FIA regulation indexes consistent when a PDF reader upgrade changes extracted passages.

## Requirements

### Requirement: Incremental index compatibility
The builder MUST reject an incremental update if a stored passage hash is absent from the current extraction.

#### Scenario: Extraction changed
- **WHEN** a stored passage cannot be reproduced
- **THEN** the builder reports the rebuild option before embedding or upserting passages

#### Scenario: Partial index
- **WHEN** all stored hashes are reproducible
- **THEN** only missing passages are scheduled for embedding
