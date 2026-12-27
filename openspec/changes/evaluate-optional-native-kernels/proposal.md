# Optional native acceleration

## Why

Rust and C++ saved under 0.11 seconds per race in nearest-sample tests. A small isolated gain does not cover cross-platform packaging costs.

## What Changes

- Decide whether any remaining CPU cost justifies an isolated native experiment.
- Assign baseline measurement and independent counterexamples to separate Sol workers. The coordinator retains only changes supported by both.

## Capabilities

### New Capabilities

None. Existing behavior remains the reference.

### Modified Capabilities

None.

## Impact

src/arcade/data.py for profiling only and local experimental benchmarks. No public dependency or API change. This proposal authorizes no release.
