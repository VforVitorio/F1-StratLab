# Design

## Context

The validator parses GitHub-rendered HTML with the standard library and calls GitHub's Markdown endpoint over `urllib`. The existing approved workflow already requires reviewable visible text and rejects placeholder-only content.

## Goals / Non-Goals

**Goals:** Close the reproduced parser and HTTP handling bypasses while keeping the existing template policy and dependencies.

**Non-Goals:** Change required PR sections, branch protection, workflow permissions, or the renderer API.

## Decisions

- Join adjacent HTML text fragments without inserting spaces, then normalize Unicode and remove invisible formatting and filler characters before checking placeholders. This preserves inline formatting while preventing text from becoming a different word during parsing.
- Count image alt text only when any explicit width and height are positive. Keep normal Markdown images with no explicit size eligible as evidence.
- Require `text/html` for renderer responses. Reject other media types instead of trying to interpret their payload.
- Catch `http.client.HTTPException` and operating-system network errors, raising a fixed message without including the response line or exception text.
- Keep tests at the parser and HTTP boundary, with a local real-socket probe for malformed status lines.

## Risks / Trade-offs

- Filtering known invisible Unicode code points may exclude unusual text used as evidence. Ordinary letters, numbers, punctuation, and whitespace remain unchanged.
- A server-side media type change will fail validation closed until explicitly reviewed.
