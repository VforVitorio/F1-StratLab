# Design

## Context

The validator parses GitHub-rendered HTML with the standard library and calls GitHub's Markdown endpoint over `urllib`. The existing approved workflow already requires reviewable visible text and rejects placeholder-only content.

## Goals / Non-Goals

**Goals:** Close the reproduced parser and HTTP handling bypasses while keeping the existing template policy and dependencies.

**Non-Goals:** Change required PR sections, branch protection, workflow permissions, or the renderer API.

## Decisions

- Join inline HTML text fragments without inserting spaces, but preserve boundaries from block elements and line breaks. Ignore hidden fallback content and text inside headings before checking section evidence.
- Decompose Unicode and remove control, combining, and filler characters before checking placeholders. Tokenize with a linear scan so repeated placeholder text cannot cause backtracking, while preserving numeric PR references and positive verification statements.
- Count image alt text only when every explicit width and height renders at least one unit. Parse the leading ASCII dimension with a linear scan that matches browser behavior. Keep normal Markdown images with no explicit size eligible as evidence.
- Reject sections made only from repeated placeholder entries, including list items, rather than only a single placeholder token.
- Require `text/html` for renderer responses. Reject other media types instead of trying to interpret their payload.
- Catch `http.client.HTTPException` and operating-system network errors, raising a fixed message without including the response line or exception text.
- Keep tests at the parser and HTTP boundary, with a local real-socket probe for malformed status lines.

## Risks / Trade-offs

- Filtering known invisible Unicode code points may exclude unusual text used as evidence. Ordinary letters, numbers, punctuation, and whitespace remain unchanged.
- A server-side media type change will fail validation closed until explicitly reviewed.
