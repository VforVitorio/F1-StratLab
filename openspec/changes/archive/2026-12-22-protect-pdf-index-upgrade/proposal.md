## Why

GHSA-vxwm-8m4v-3m2w affects the FIA PDF reader. The patched reader produces different passages for the same source PDFs.

## What Changes

Require pypdf 7.2.0 or later and stop incremental indexing when existing passages cannot be reproduced.

## Capabilities

### New Capabilities

- `pdf-index-upgrade` guards incremental writes after parser upgrades.

## Impact

Only the offline builder changes. Existing Qdrant collections remain readable.
