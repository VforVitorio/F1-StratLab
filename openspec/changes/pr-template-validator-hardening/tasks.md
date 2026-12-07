# Tasks

## 1. Validator hardening

- [x] 1.1 Add regressions for invisible Unicode marks, precomposed and combining accents, inline-fragment headings and placeholders, block-separated placeholders, hidden ruby fallback, mixed and adjacent placeholder phrases, h1/h3 boundaries, heading-contained images, subpixel and malformed dimensions, numeric PR links, and positive verification statements; ensure matching remains bounded and verify focused parser tests pass.
- [x] 1.2 Require the expected renderer content type and safely handle malformed HTTP responses; verify focused HTTP tests and a local real-socket malformed-response probe.

## 2. Integration verification

- [x] 2.1 Run the focused infrastructure suite, lint and format checks, strict OpenSpec validation, and the real GitHub GFM probe.
- [x] 2.2 Validate the live PR body and verify all available GitHub checks on the pushed head; record the unavailable bootstrap template status.
