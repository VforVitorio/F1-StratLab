# pitwall-text-segments Specification

## Purpose
Keep text literal and separate badge data from its visual presentation.

## Requirements

### Requirement: Render literal text and badges
PITWALL SHALL render card and plan text as literal text and badges as typed segments.

#### Scenario: Radio punctuation
- **WHEN** a transcript contains angle brackets, ampersands and apostrophes
- **THEN** it appears unchanged up to the existing truncation limit

#### Scenario: Compound and flag markers
- **WHEN** a card or plan includes a badge
- **THEN** React preserves its label and colours without parsing HTML
