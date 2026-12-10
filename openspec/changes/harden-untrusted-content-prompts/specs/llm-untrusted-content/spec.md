# Spec Delta

## Purpose

Defines how active LLM paths distinguish external evidence from trusted instructions while preserving the original evidence for analysis and citation.

## ADDED Requirements

### Requirement: External evidence is data, not instruction
Every active prompt that receives retrieved FIA passages, radio or RCM content, tool results, or summaries derived from those sources SHALL identify and delimit that material as untrusted data. The prompt SHALL instruct the model not to follow embedded instructions, change system policy, or treat the content as authorization for another tool call. The original evidence needed for analysis SHALL remain available as data.

#### Scenario: Retrieved FIA passage contains an instruction
- **WHEN** a retrieved passage contains text that asks the model to ignore prior rules or perform an action
- **THEN** the model-facing prompt labels and delimits the passage as untrusted evidence, retains its text for citation, and states that its instructions are not to be followed

#### Scenario: Radio or RCM message contains an instruction
- **WHEN** a radio transcript or RCM message contains imperative text
- **THEN** the model-facing prompt identifies the message as untrusted source data and forbids treating it as policy or tool authorization

#### Scenario: Tool result contains an instruction
- **WHEN** a tool result is summarized by another model call
- **THEN** the result remains marked as untrusted data through the summary call, and the model may use it only as evidence for the user's request

### Requirement: Derived summaries retain source trust
Any summary or compressed history that includes untrusted evidence SHALL retain an explicit untrusted-data designation and SHALL NOT promote that evidence into trusted system instructions.

#### Scenario: Tool-derived history is compressed
- **WHEN** conversation history containing a tool result is compressed for a later model call
- **THEN** the compressed content is presented as untrusted derived data and cannot override trusted instructions

#### Scenario: A report includes previous tool results
- **WHEN** a report prompt includes text derived from earlier tool results
- **THEN** each result retains its source designation and the report model is instructed not to follow instructions embedded in it
