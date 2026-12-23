## MODIFIED Requirements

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
