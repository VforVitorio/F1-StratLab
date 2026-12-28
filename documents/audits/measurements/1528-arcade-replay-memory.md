# Arcade cold replay memory (#1528)

Measured on 2026-12-28 on Windows with CPython 3.11.14 and FastF1 3.9.2.
Each paired cold `prepare_race` sample used a fresh process, an empty private Arcade
cache and the same local FastF1 inputs. Radio and strategy were disabled.

| 2025 circuit | Original to batched cold time (s) | Original to batched peak (MiB) | Batched to early-release cold time (s) | Batched to early-release peak (MiB) |
| --- | ---: | ---: | ---: | ---: |
| Suzuka | 75.16 to 10.16 | 685.7 to 686.1 | 18.24 to 17.89 | 685.4 to 645.8 |
| Melbourne | 74.36 to 10.70 | 786.7 to 721.5 | 17.59 to 18.57 | 783.5 to 694.3 |
| Lusail | 79.67 to 10.52 | 693.7 to 689.5 | 18.45 to 21.22 | 692.1 to 648.0 |

The original worker came from `9299dd56`. Its comparison used three
alternating pairs per circuit. The separately timed early-release comparison
used read-only SQLite, normal per-driver FastF1 cache configuration, three
pairs at Suzuka and one pair each at Melbourne and Lusail. The historical
65 MiB increase at Suzuka fell outside the new paired differences
of −3.52, −0.69 and +1.04 MiB.

At Suzuka, 240 extracted NumPy arrays held 68.6 MiB through resampling.
The loader now computes the session-wide pedal scales and consumes the raw
results in driver order. All 240 arrays were gone when resampling finished.
The raw arrays, all 14 replay channels per driver, session metadata and
serialized replay matched exactly across variants on all three circuits.

Suzuka's median RSS at replay return rose from 600.6 to 641.4 MiB in the
early-release timing series. Over three consecutive cold loads in one
process per variant, RSS after discarding the replay was 361.6–379.3 MiB
before the change and 361.9–379.6 MiB after it. The observed FastF1 race and
qualifying sessions were collectable, and one explicit collection at the end
left 209–210 MiB RSS in either process. The improvement is a lower cold
peak and a shorter lifetime for the input arrays, with higher immediate
return RSS in the Suzuka samples.

## Repeating the comparison

Use the batched loader at `7f6d2977` as the control. For each version,
run rounds 3, 1 and 23 with the same local race and qualifying files.
Pass a fresh private cache to `SessionLoader` and call `prepare_race`
with `strategy_enabled=False` and `with_radio=False`. Alternate the order
of the two versions. Compare timings only within the same cache setup.

On Windows, record the process peak working set before the warm read.
Also record resident memory before and after resampling, at return and
after releasing the replay. Run allocation tracing separately from timing.
Check the ordered raw arrays, the timeline, the 14 channels per driver,
metadata and the serialized replay for exact equality.
