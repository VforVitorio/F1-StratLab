## Execution

- [x] 1. Measure the main baseline and add timing evidence.
- [x] 2. Run CPU installation independently and verify failure propagation.
- [x] 3. Compare two and four workers with identical coverage and inspect expensive tests.
- [x] 4. Compare uv cache restoration and fresh setup.
- [x] 5. Exercise concurrent browser scenarios and validate the built bundle.
- [x] 6. Check path selection, count floors and skip diagnostics.
- [x] 7. Review independently, remove experiments and verify the promotion tree.

## Verification

The [worker experiment](https://github.com/VforVitorio/F1-StratLab/actions/runs/52316904700) alternated worker counts on two runners. All ten trials executed 2,180 cases with 302 skips. Four workers took a median 69 seconds versus 77 for two. Restoring uv and syncing took 33 seconds versus 19 without the cache. The experiment also exposed a missing interpreter in the independent installation job. Its failure blocked the aggregate.

The [corrected run](https://github.com/VforVitorio/F1-StratLab/actions/runs/52318398647) passed with an explicit interpreter install. Python 3.12 and the CPU check ran concurrently. The built UI passed all three packaging checks and both browser scenarios. Independent controls failed on a missing asset and either missing page. The merge preview changed only CI, the guide and this record.
