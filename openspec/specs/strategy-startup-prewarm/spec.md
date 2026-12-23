# strategy-startup-prewarm Specification

## Purpose

Coordinate local strategy model loading and radio preparation across Arcade and the modular CLI.

## Requirements

### Requirement: Profile-specific model preparation
Arcade and the modular CLI SHALL share one model warmup function. Provider graphs, RAG embeddings and Qdrant SHALL remain lazy unless inference or explicitly enabled compute warmup requests them.

#### Scenario: Offline replay
- **WHEN** either consumer starts without an LLM
- **THEN** it warms pace without loading the rich tire, situation or pit instances or creating a provider client

#### Scenario: Rich replay
- **WHEN** either consumer starts with a provider and default warmup
- **THEN** it prepares pace, situation, pit and tire models without invoking the provider

#### Scenario: Radio NLP
- **WHEN** the modular CLI prepares its live display
- **THEN** it warms the radio NLP pipeline under output suppression
- **AND** Arcade defers that pipeline to the first message

#### Scenario: Explicit compute warmup
- **WHEN** an online profile explicitly requests extended preparation
- **THEN** prepare the relevant clients, graphs and retriever, bound the provider probe and report failures

### Requirement: Independent startup stages
Arcade SHALL finish both model preparation and season loading before preparing radio. A model warmup failure SHALL allow inference to retry.

#### Scenario: Worker unavailable
- **WHEN** the season worker cannot start
- **THEN** Arcade runs the stages sequentially once each

#### Scenario: Invalid season
- **WHEN** season loading fails
- **THEN** the connector reports the error and publishes no decision

### Requirement: Optional radio data
The system SHALL keep usable local tables when audio download fails and SHALL check cancellation between clips.

#### Scenario: Partial corpus
- **WHEN** audio download fails but race control data exists
- **THEN** the replay keeps those messages and cached transcripts without attempting missing audio

#### Scenario: No tables
- **WHEN** both tables are missing
- **THEN** Arcade continues without radio and the modular CLI can use its configured synthetic cadence

#### Scenario: Stop during transcription
- **WHEN** Arcade observes cancellation after a clip
- **THEN** it saves completed transcripts and starts no further clip
