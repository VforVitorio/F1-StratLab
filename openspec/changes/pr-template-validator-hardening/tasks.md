# Tasks

## 1. Validator hardening

- [x] 1.1 Add regressions for invisible fillers, inline-fragment headings and placeholders, block-separated placeholders, hidden ruby fallback, repeated placeholder lists, and zero or invalid image dimensions; update the parser and verify focused parser tests pass.
- [x] 1.2 Require the expected renderer content type and safely handle malformed HTTP responses; verify focused HTTP tests and a local real-socket malformed-response probe.

## 2. Integration verification

- [ ] 2.1 Run the focused infrastructure suite, lint and format checks, strict OpenSpec validation, and the real GitHub GFM probe; verify the complete PR checks after pushing.
