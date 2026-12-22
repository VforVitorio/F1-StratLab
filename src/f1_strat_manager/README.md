# Shared data cache

Cross-cutting infrastructure that does not belong to any single domain
sub-package under `src/`. Hosts the first-run data bootstrap (HuggingFace
Hub downloader) and the friendly-name → on-disk-slug resolver used by the
radio corpus pipeline.

The package is intentionally **lightweight**, zero pandas, no NLP models,
no agent imports, so the bootstrap path stays cheap on first install and
the slug resolver can be imported by both the data-cache layer and the
NLP runner without circular dependencies.

---

## Files

| File | Description |
|---|---|
| [`data_cache.py`](data_cache.py) | Resolves the canonical data directory and prepares the selected race from the pinned Hugging Face dataset |
| [`gp_slugs.py`](gp_slugs.py) | `COUNTRY_SLUG_BY_GP` static dict + `resolve_gp_slug(gp_name)` function. The single source of truth that translates CLI / featured-laps friendly names (`Sakhir`, `Imola`, `Marina Bay`, ...) into the on-disk slugs the radio dataset builder writes (`bahrain`, `italy_imola`, `singapore`, ...). Multi-race countries (Italy, United States) carry a circuit suffix |
| `__init__.py` | Package docstring; no re-exports |

---

## Data directory

`get_data_root()` returns an absolute directory. `F1_STRAT_DATA_ROOT` takes
precedence. Relative overrides resolve from the process working directory, and
`~` expands to the user's home directory. A source checkout defaults to
`<repo>/data`. A wheel defaults to `~/.f1-strat/data`, including when its virtual
environment sits inside a checkout. `get_models_root()` uses `models/` under
that same directory.

## Preparing a race

`ensure_strategy_data(year, gp_name, show_progress=True)` prepares a 2025 race
for the CLI, Arcade and backend. It returns the directory containing the race
laps and metadata. The same call checks for the season's featured laps and the
required model checkpoints, including the radio NLP checkpoints. A complete
cache takes the local path immediately. An incomplete cache requests the missing
files from the pinned dataset in one snapshot. A custom root can have any
directory name. The Hub's `data/` prefix is stripped when files move into place.

The December 22, 2026 file listing for the pinned revision puts a cold
Melbourne preparation at 5.79 GB across 160 files. With the shared assets
cached, the Melbourne race data accounts for about 501 kB. Team-radio audio
is fetched per race through `ensure_radio_corpus(year, gp_name)` when needed.
[Pinned Hugging Face dataset](https://huggingface.co/datasets/VforVitorio/f1-strategy-dataset/tree/f42c686616d6c0ec60346a9c68192e119c4251fe)

`F1_STRAT_OFFLINE=1` disables Hub downloads. `F1_STRAT_NO_FIRST_RUN=1` skips the
strategy snapshot and the legacy setup command. If strategy data is still
missing, `ensure_strategy_data()` raises an error naming the race or asset.
`HF_TOKEN` supplies Hub credentials when a dataset requires authentication.

---

## `gp_slugs.py`, friendly name → slug

The CLI passes friendly GP names (`Sakhir`, `Marina Bay`, `Yas Island`,
`Imola`, …) but the radio dataset builder writes folders by lower-cased
country (`bahrain`, `singapore`, `united_arab_emirates`, `italy_imola`, …).
This module is the **only** place that translates between the two, so the
runner, the FastAPI endpoints, and the lazy first-run downloader stay in
sync.

Multi-race countries (Italy = Imola + Monza, United States = Miami + Austin
+ Las Vegas) get a circuit suffix appended to the country slug, see
`src/data_extraction/openf1/radio_dataset_builder.py` for the static
`_MULTI_RACE_COUNTRIES = {"Italy", "United States"}` set on the build side.

`resolve_gp_slug` accepts both forms (friendly name *and* canonical slug)
and falls through silently for the canonical form, so callers can pass the
output of a previous resolution back in without an error, useful for the
retry-after-partial-download path inside `ensure_radio_corpus`.

Imported by:

- [`src/nlp/radio_runner.py`](../nlp/radio_runner.py), re-exports
  `COUNTRY_SLUG_BY_GP` and `resolve_gp_slug` so consumers can stay on the
  `radio_runner` namespace
- [`src/f1_strat_manager/data_cache.py`](data_cache.py), calls
  `resolve_gp_slug` from inside `ensure_radio_corpus` to compute the
  per-GP audio directory path
