# Proposal

## Why

The PR template validator has reproducible bypasses that let invisible or placeholder-only content pass. It can also accept a non-HTML renderer response or expose malformed HTTP status text through an uncaught exception.

## What Changes

- Correctly join and normalize rendered text before validating headings and placeholders.
- Ignore zero-sized images and invisible filler characters as review evidence.
- Require the GitHub renderer to return `text/html` and handle malformed HTTP responses with a generic error.
- Add focused regression coverage for the reproduced cases.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This implements the existing `repository-contribution-workflow` requirement that incomplete, placeholder-only, or invisible content fails validation. No contract change is intended, so this change sets `skip_specs: true`.

## Impact

Updates `scripts/pr_template_policy.py`, its infrastructure tests, and OpenSpec implementation notes. No dependencies or GitHub permissions change.
