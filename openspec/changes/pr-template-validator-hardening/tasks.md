# Tasks

## 1. Validator hardening

- [x] 1.1 Add regressions for invisible Unicode marks, inline-fragment headings and placeholders, block-separated placeholders, hidden ruby fallback, repeated placeholder lists, placeholder-prefix variants, heading-contained images, and subpixel dimensions; ensure placeholder matching remains bounded and verify focused parser tests pass.
- [x] 1.2 Require the expected renderer content type and safely handle malformed HTTP responses; verify focused HTTP tests and a local real-socket malformed-response probe.

## 2. Integration verification

- [x] 2.1 Run the focused infrastructure suite, lint and format checks, strict OpenSpec validation, and the real GitHub GFM probe; verify the complete PR checks after pushing.
