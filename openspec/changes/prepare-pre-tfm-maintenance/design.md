# Design

## Context

Planning snapshot, 2027-01-01. Parent main 4e757339 shipped v2.7.18 with Telemetry cb1771e. #1407 closed after the 37-state workflow passed. Earlier handoffs still say pending. Refresh all refs and issue states before use. The existing measure-strategy-stability directory belongs to #208. Preserve it and unrelated local files.

## Goals / Non-Goals

Give the next coordinator enough evidence to decide what to fix before #208. Keep a working release available. Leave #208 implementation, #209, post-TFM #724, NumPy 2, PyArrow, TypeScript 7 and Rival Agent outside this batch. The scanner update does not fix vulnerable packages.

## Decisions

1. **Review the two PRs separately.** Both currently target main. #1576 at b10ffabb changes two reusable OSV workflows. #1482 at 90c96a21 touches the PITWALL package and lock. Its only reported check was skipped. Never infer compatibility from mergeability. Compare each exact head against its base using identical inputs. Recheck approval if the head changes. Use the same checkout sequentially for revision changes. Keep untrusted PR validation isolated from secrets and write credentials.
2. **Reconcile the December 4 checklist before inventing work.** Use the private project note project_tfm_pre_tfm_code_prerequisites_checklist as a list of claims. For each item record current evidence, status, remaining work, owner and whether it blocks #208 or the TFM. For example, data_cache.py now pins HF_DATASET_REVISION. Verify the actual resolved data before claiming full season availability. Do not copy private notes into public artifacts.
3. **Prove execution, not collection.** Both tests/mc/test_strategy_goldens.py and test_projection_golden.py have model guards. Compare clean CI with local assets using the same node IDs. The CI marker filter and JUnit results matter even when the suite is green. Never bless new scores or download all models just to avoid a skip.
4. **Count events before comparing totals.** Separate scheduled races, unique race sessions, available files and eligible observations. Compare season, round, session type and source identifiers. Treat the Spain to Barcelona alias in scripts/measure_mc_tables.py as a clue. Check dates and content hashes before classifying a duplicate. Different cohorts can legitimately have different counts.
5. **Publish verified claims.** Separate operational commands and release facts from strategy assumptions. Follow docs/pages through scripts/prerender_docs.mjs and .github/workflows/docs.yml to gh-pages and docs.f1stratlab.com. The marketing site is separate. Change it only under separate scope.

## Risks / Trade-offs

- A successful PR scan can coexist with failing full scans. Keep PyArrow and Bleach visible, check current advisories and distinguish new failures from existing findings. Never add a waiver to make the gate pass.
- A green test with a missing fixture can conceal a skip. Require a deliberate failure in an isolated test copy and a clean rerun. No edits to protected agents, scoring, random order, either five-lap window, the 500 common draws or the separate 50 N26 samples.
- If evidence is insufficient, report the exact missing source. Do not mark the item resolved. Reuse an existing issue before proposing a narrowly scoped follow-up. Include reproduction, impact, acceptance criteria and an owner. No issue quota.

## Migration Plan

Planning grants no write access to GitHub. Once authorized, preserve the existing PR targets and use topic branches to dev then main for new changes. Keep corrections separate and reversible. Promote Telemetry first if its README changes, then pin the actual merged revision. Verify the resulting main trees and live documentation. If a change regresses behavior, withhold it or propose a focused revert. Do not rewrite shared history or publish a release.
