# Spec Delta

## Purpose

Ensures regulation passages are treated as verified FIA evidence only when their source document can be traced to an approved FIA publication for the relevant season.

## ADDED Requirements

### Requirement: Indexed regulation evidence has auditable FIA provenance
The maintained FIA RAG corpus SHALL be traceable to approved FIA publications by document type, season, source, and content hash. Manually maintained copies SHALL have their FIA source and correction status verified before they are described as authoritative evidence.

#### Scenario: Maintained corpus is audited
- **WHEN** the FIA index is built or reviewed
- **THEN** every indexed document can be matched to an approved FIA publication, its season and document type, and the manifest hash

#### Scenario: Manually maintained local PDF
- **WHEN** an operator supplies a local copy outside the downloader
- **THEN** the copy is treated as verified FIA evidence only after its official source, season, correction status, and hash are checked and documented

#### Scenario: Unverified or mismatched local PDF
- **WHEN** a local PDF has no approved source record or its hash does not match that record
- **THEN** the audit does not count it as verified FIA evidence, and the issue remains open until the discrepancy is resolved

#### Scenario: An indexed FIA edition changes
- **WHEN** a source pin changes or an indexed FIA document is removed
- **THEN** incremental indexing refuses to mix the new source set with stale Qdrant chunks, and a full rebuild is required
