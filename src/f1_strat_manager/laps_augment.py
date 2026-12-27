"""Restore onto the featured laps frame the columns its producer drops.

**Every consumer of `laps_featured_<year>.parquet` must call `augment_featured_laps`.**
Reading the parquet directly is a bug, and it has been one three times now.

N04 drops `Time` (session elapsed) with a comment saying it is "already converted to
`*_s`". It is not: there is no `Time_s` in any published featured parquet. But N11 trains
its overtake gap as `abs(row_x["Time_s"] - row_y["Time_s"])`, so without it the agent
falls back to a single lap's LapTime delta, and two cars 20 s apart lapping within 0.5 s
of each other read as "in the DRS window".

Measured on Lusail 2024, 629 position-adjacent pairs:

    mean gap fed to N12: 0.453 s   |  truth: 3.113 s
    "in DRS window":     91.1%     |  truth: 20.5%
    worst pair:  BOT vs LAW L27 -> model told 0.130 s, real gap 21.066 s

This lives in the PARENT package on purpose. It used to live in the telemetry backend's
loader, which meant the backend was fixed and every other consumer was not: the CLI
(`f1-sim`, the TFG's PMV) read the parquet straight from disk and shipped the degraded
gap on 100% of calls. The data layer belongs to whoever owns the data, and the submodule
consumes it: not the other way round.

`PitInTime` is deliberately NOT restored, though raw has it: a car only carries one on
the lap it actually pits, and those are precisely the laps N04's `IsAccurate` filter
drops. Measured: 44/1067 raw Lusail laps have one and 0% survive into featured, so a
merge could only ever restore nulls. Deriving `active_pitstop_count` from `Stint` /
`TyreLife` resets is the real answer; faking it with a structurally-empty column is not.
"""

from __future__ import annotations

import logging
from math import isfinite
from pathlib import Path
from typing import Callable, Dict, Optional

import pandas as pd

from src.f1_strat_manager.gp_slugs import resolve_gp_key
from src.f1_strat_manager.tyre_stint_repair import find_misplaced_boundaries, repair_tyre_stints
from src.f1_strat_manager.weather_restore import (
    WEATHER_COLUMNS,
    normalise_rainfall,
    read_race_weather,
    weather_for_decisions,
    weather_for_race,
)

logger = logging.getLogger(__name__)

# Raw column -> the name the models were trained on.
RAW_COLUMNS_TO_RESTORE: Dict[str, str] = {
    "Time": "Time_s",  # timedelta -> seconds, matching the trained feature
    "TrackStatus": "TrackStatus",
}

_JOIN_KEYS = ["GP_Name", "Driver", "LapNumber"]

# Inverted from gp_slugs.FOLDER_ALIASES (keyed folder -> friendly) so the one place that
# owns circuit renames stays the one place. Reversing at import keeps this from becoming
# a second, drifting copy.
try:
    from src.f1_strat_manager.gp_slugs import FOLDER_ALIASES as _FOLDER_ALIASES

    _FRIENDLY_TO_FOLDER: Dict[str, str] = {v: k for k, v in _FOLDER_ALIASES.items()}
except ImportError as exc:  # pragma: no cover
    # gp_slugs failed to import, or FOLDER_ALIASES was renamed/removed there
    # (a `from X import NAME` raises ImportError for both). FOLDER_ALIASES is
    # a plain dict literal in gp_slugs.py, so the dict-comprehension line
    # below cannot itself raise anything else. This falls back to a single
    # stale entry, so it is worth a warning rather than a fully silent degrade.
    logger.warning(
        "Could not load FOLDER_ALIASES from gp_slugs (%s); falling back to a "
        "single hardcoded Miami mapping. _raw_race_dir may misresolve other "
        "renamed circuits.",
        exc,
    )
    _FRIENDLY_TO_FOLDER = {"Miami": "Miami_Gardens"}


def _default_data_root() -> Path:
    """The repo's data root, resolved the way the rest of the parent package does."""
    from src.f1_strat_manager.data_cache import get_data_root

    return get_data_root()


def _resolve_within(path: Path, directory: Path) -> Optional[Path]:
    """Resolve a path only when links keep it inside the intended data directory."""
    try:
        resolved = path.resolve()
        boundary = directory.resolve()
        if resolved == boundary:
            return None
        resolved.relative_to(boundary)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved


def _raw_race_dir(data_root: Path, year: int, gp_name: str) -> Optional[Path]:
    """Raw per-race directory for a featured `GP_Name`.

    Three forms have to be tried, and the third is not optional: the raw dirs mostly
    match `GP_Name` exactly, the underscore variant covers the space-vs-underscore forms
    FastF1 emits (`Marina Bay` -> `Marina_Bay`), and a small number of circuits were
    simply renamed on disk (`Miami` -> `Miami_Gardens`). Skipping the rename cost Miami
    its whole augmentation on the first pass, 3.8% of the season silently unfixed, which
    is exactly the silent-miss class this work is about.
    """
    root = data_root.resolve()
    raw_root = _resolve_within(root / "raw", root)
    if raw_root is None:
        return None
    base = _resolve_within(raw_root / str(year), raw_root)
    if base is None:
        return None

    names = dict.fromkeys(
        (
            gp_name,
            gp_name.replace(" ", "_"),
            _FRIENDLY_TO_FOLDER.get(gp_name, gp_name),
        )
    )
    for name in names:
        candidate = _resolve_within(base / name, base)
        if candidate is None or not candidate.is_dir():
            continue
        if any(
            _resolve_within(candidate / filename, candidate) is None
            for filename in ("laps.parquet", "weather.parquet")
        ):
            continue
        return candidate
    return None


STINT_COLUMNS = ("Stint", "TyreLife", "Compound")
_STINT_CORRECTION_WINDOWS = "stint_correction_windows"
_DECISION_WEATHER = "decision_weather"
_DECISION_CUTOFF = "decision_cutoff"
_UNKNOWN_WEATHER = (None,) * len(WEATHER_COLUMNS)
_RETROSPECTIVE_COLUMNS = (
    "lap_time_pct_of_race_fastest",
    "race_phase",
    "laps_remaining",
    "FuelLoad",
    "FuelEffect",
    "FuelAdjustedLapTime",
    "FuelAdjustedDegAbsolute",
    "FuelAdjustedDegPercent",
    "DegradationRate",
    "CumulativeDeg",
    "DegAcceleration",
)


class _SeasonWindows(dict):
    """JSON-compatible attrs shared by dataframe slices and treated as read-only."""

    def __deepcopy__(self, _memo: dict) -> _SeasonWindows:
        return self


def _windows_for(laps: pd.DataFrame, key: str, year: int | None) -> dict:
    windows = laps.attrs.get(key)
    if not isinstance(windows, dict) or "year" not in windows:
        return {}
    source_year = windows["year"]
    if year is not None and source_year != year:
        return {}
    if "Year" in laps:
        years = pd.to_numeric(laps["Year"], errors="coerce")
        if not years.eq(source_year).fillna(False).all():
            return {}
    return windows["races"]


def _stint_corrections(
    original: pd.DataFrame, repaired_raw: pd.DataFrame, gp_name: object
) -> pd.DataFrame:
    """The repaired tyre-stint columns for one race, keyed for the featured join.

    Carried separately from the `Time_s`/`TrackStatus` merge because these three columns
    ALREADY exist on the featured frame: they have to overwrite, not be appended, and a
    plain merge would silently produce `_x`/`_y` pairs that no consumer reads.
    """
    changed = pd.Series(False, index=repaired_raw.index)
    for column in STINT_COLUMNS:
        before, after = original[column], repaired_raw[column]
        # A missing value on just one side is a change, including nullable dtypes.
        changed |= (before.isna() ^ after.isna()) | before.ne(after).fillna(False)

    corrections = repaired_raw.loc[changed, ["Driver", "LapNumber", *STINT_COLUMNS]].copy()
    corrections["GP_Name"] = gp_name
    # An explicit marker, because the repair's most important output is a NULL: nulling a
    # fabricated age writes NaN, and a mask built from "the patched value is not NaN"
    # would silently skip exactly those rows, leaving the invented integer in the featured
    # frame. Today every affected lap also carries a numeric Stint, so such a mask happens
    # to work -- on an accident of the data, not by construction.
    corrections["_repaired"] = True
    return corrections


def _apply_stint_corrections(
    augmented: pd.DataFrame,
    corrections: list[pd.DataFrame],
    *,
    log: bool = True,
) -> pd.DataFrame:
    """Overwrite only the laps the stint repair actually corrected.

    Row-scoped on purpose: a lap the repair did not touch keeps its published value byte
    for byte, so this cannot quietly rewrite the 69 healthy races.
    """
    if not corrections:
        return augmented

    patch = pd.concat(corrections, ignore_index=True)
    merged = augmented.merge(patch, on=_JOIN_KEYS, how="left", suffixes=("", "_fixed"))

    # The marker, not the patched values, decides which rows to overwrite: a repaired lap
    # can legitimately carry NaN (that is what nulling a fabricated age produces), and
    # inferring "touched" from the values would drop exactly those rows.
    touched = merged["_repaired"].notna()
    for column in STINT_COLUMNS:
        merged.loc[touched, column] = merged.loc[touched, f"{column}_fixed"]
    merged = merged.drop(columns=["_repaired", *[f"{c}_fixed" for c in STINT_COLUMNS]])

    if log:
        logger.info(
            "Applied %d repaired tyre-stint lap(s) from the raw parquets (#790)",
            int(touched.sum()),
        )
    return merged


def _stint_correction_windows(
    featured: pd.DataFrame,
    original: pd.DataFrame,
    repaired: pd.DataFrame,
    gp_name: object,
    touched_drivers: list[str],
) -> list[tuple[int, dict]]:
    """Store the rows whose retrospective values need a later boundary as evidence."""
    affected = original.loc[original["Driver"].astype(str).isin(touched_drivers)]
    boundaries_by_driver = {
        driver: [boundary for _, boundary in find_misplaced_boundaries(rows)]
        for driver, rows in affected.groupby("Driver", sort=False, dropna=False)
    }
    boundaries = sorted({lap for laps in boundaries_by_driver.values() for lap in laps})
    published = featured.loc[featured["GP_Name"] == gp_name, [*_JOIN_KEYS, *STINT_COLUMNS]]
    windows = []
    for boundary in boundaries:
        pending = [
            driver
            for driver, laps in boundaries_by_driver.items()
            if laps and max(laps) >= boundary
        ]
        raw_prefix = affected.loc[
            affected["Driver"].isin(pending) & (affected["LapNumber"] < boundary)
        ]
        # The age-nulling rules use evidence through the affected row. Only a misplaced
        # boundary can revise an earlier lap, so one prefix per boundary is sufficient.
        repaired_prefix, _ = repair_tyre_stints(raw_prefix)
        different = _stint_corrections(repaired.loc[raw_prefix.index], repaired_prefix, gp_name)

        # Where prefix repair left a raw row alone, keep its original FEATURED values.
        # The existing join deliberately overwrites only the rows repaired in raw data.
        patch = different[_JOIN_KEYS].merge(published, on=_JOIN_KEYS)
        prefix_corrections = _stint_corrections(raw_prefix, repaired_prefix, gp_name)
        patch = _apply_stint_corrections(patch, [prefix_corrections], log=False)
        patch["_repaired"] = True
        records = patch.astype(object).where(patch.notna(), None).to_dict(orient="list")
        windows.append((int(boundary), records))
    return windows


def decision_laps_at(
    laps: pd.DataFrame, lap: int | None, *, year: int | None = None
) -> pd.DataFrame:
    """Return the observed laps and stint values available at the inclusive cutoff."""
    if lap is None:
        return laps
    if "LapNumber" not in laps:
        return laps.iloc[:0]
    prefix = laps.loc[pd.to_numeric(laps["LapNumber"], errors="coerce") <= lap]
    windows = _windows_for(laps, _STINT_CORRECTION_WINDOWS, year)
    if not windows or prefix.empty or "GP_Name" not in prefix:
        return prefix

    patches = []
    for gp_name in prefix["GP_Name"].unique():
        for boundary, records in windows.get(gp_name, ()):
            if lap < boundary:
                if records["Driver"]:
                    patches.append(pd.DataFrame(records))
                break
    if not patches:
        return prefix
    restored = _apply_stint_corrections(prefix, patches, log=False)
    restored.index = prefix.index
    restored.attrs = prefix.attrs.copy()
    return restored


def _weather_by_driver(raw: pd.DataFrame, weather: pd.DataFrame) -> dict:
    """Align once at load time, including raw laps absent from the featured frame."""
    timed = raw.dropna(subset=["Time", "Driver", "LapNumber"])
    aligned = weather_for_decisions(timed, weather)[list(WEATHER_COLUMNS)].astype(float)
    readings = (
        aligned.astype(object).where(aligned.notna(), None).itertuples(index=False, name=None)
    )
    times = timed["Time"].astype("timedelta64[ns]").astype("int64")
    by_driver: dict = {}
    for driver, lap, finish, values in zip(timed["Driver"], timed["LapNumber"], times, readings):
        by_driver.setdefault(driver, {}).setdefault(str(int(lap)), (finish, values))
    return by_driver


def decision_weather_at(
    laps: pd.DataFrame, driver: str, lap: int, *, year: int | None = None
) -> pd.DataFrame:
    """Finalize an observed prefix with causal weather and bounded metadata."""
    gp_names = laps["GP_Name"].dropna().unique() if "GP_Name" in laps else ()
    gp_name = str(gp_names[0]) if len(gp_names) == 1 else None
    if year is None and "Year" in laps:
        years = pd.to_numeric(laps["Year"], errors="coerce").dropna().unique()
        if len(years) == 1:
            year = int(years[0])
    projection = [gp_name, year, driver, lap]
    if laps.attrs == {_DECISION_CUTOFF: projection}:
        return laps

    races = _windows_for(laps, _DECISION_WEATHER, year)
    timings = races.get(gp_name, {})
    cutoff = timings.get(driver, {}).get(str(lap))
    if cutoff is None or not {"Driver", "LapNumber"}.issubset(laps.columns):
        weather = dict.fromkeys(WEATHER_COLUMNS, float("nan"))
    else:
        weather = _weather_at_cutoff(laps, timings, cutoff)

    projected = laps.drop(columns=list(_RETROSPECTIVE_COLUMNS), errors="ignore").assign(**weather)
    # Imputed circuit speeds can include same-season telemetry from later laps.
    if {"mean_sector_speed_imputed", "mean_sector_speed"}.issubset(projected.columns):
        imputed = projected["mean_sector_speed_imputed"].eq(True).fillna(False)
        if imputed.any():
            traps = projected.reindex(columns=["SpeedI1", "SpeedI2", "SpeedFL"])
            projected.loc[imputed, "mean_sector_speed"] = traps.mean(axis=1, skipna=False)
            projected.loc[imputed, "mean_sector_speed_imputed"] = False
    projected.attrs = {_DECISION_CUTOFF: projection}
    return projected


def _weather_at_cutoff(laps: pd.DataFrame, timings: dict, cutoff: tuple) -> dict:
    cutoff_time, cutoff_weather = cutoff
    rows = []
    lap_numbers = pd.to_numeric(laps["LapNumber"], errors="coerce")
    for code, lap_number in zip(laps["Driver"], lap_numbers):
        row = None
        if pd.notna(lap_number) and isfinite(lap_number):
            row = timings.get(code, {}).get(str(int(lap_number)))
        if row is None:
            rows.append(_UNKNOWN_WEATHER)
        else:
            finish, weather = row
            rows.append(weather if finish <= cutoff_time else cutoff_weather)
    values = pd.DataFrame(rows, columns=list(WEATHER_COLUMNS), index=laps.index, dtype=float)
    return {column: values[column] for column in WEATHER_COLUMNS}


def decision_laps_for_state(
    laps: pd.DataFrame,
    driver: str,
    lap: int | None,
    *,
    gp_name: str,
    year: int | None,
) -> pd.DataFrame:
    """Prepare one race's observed rows for the tyre and pit state adapters."""
    if year is not None and "Year" in laps:
        laps = laps.loc[pd.to_numeric(laps["Year"], errors="coerce").eq(year)]
    if gp_name and "GP_Name" in laps:
        names = set(laps["GP_Name"].dropna().astype(str))
        gp_key = resolve_gp_key(names, gp_name)
        laps = laps.loc[laps["GP_Name"].eq(gp_key)]
    if lap is None:
        return decision_weather_at(laps.iloc[:0], driver, 0, year=year)

    observed = decision_laps_at(laps, lap, year=year)
    if "LapNumber" in observed:
        numbers = pd.to_numeric(observed["LapNumber"], errors="coerce")
        positive = numbers.ge(1)
        if not positive.all() or not pd.api.types.is_numeric_dtype(observed["LapNumber"]):
            observed = observed.loc[positive].assign(LapNumber=numbers.loc[positive])
    return decision_weather_at(observed, driver, lap, year=year)


def augment_featured_laps(
    df: pd.DataFrame,
    year: int,
    data_root: Optional[Path] = None,
    root_resolver: Optional[Callable[[], Path]] = None,
) -> pd.DataFrame:
    """Merge `Time_s` / `TrackStatus` onto a featured laps frame, from the raw parquets.

    --- WHERE TO CHANGE IF THE ARTEFACT CHANGES ---
    This runs at LOAD time on purpose, not as a rewrite of the parquet. The featured
    parquet is published on Hugging Face and pulled by `scripts/download_data.py`, so a
    locally-patched file would be silently reverted by the next download; and its only
    producer is a read-only notebook (N04). Merging here is immune to both: nothing to
    re-upload, no divergence from the published dataset, no fork of the pipeline.

    The join is safe: `(GP_Name, Driver, LapNumber)` is unique in the featured frame and
    every featured row is a subset of raw. A race whose raw parquet is absent is skipped
    with a warning rather than failing: the agents' existing fallbacks then behave as
    they did before, which is the old status quo rather than a new failure.

    Args:
        df: A featured laps frame, as read from `laps_featured_<year>.parquet`.
        year: The season, used to locate the raw per-race directories.
        data_root: Data root override. The telemetry backend passes its own resolver's
            answer, since it honours `$F1_STRAT_DATA_ROOT` and a different `.git` walk.
        root_resolver: Callable form of the same, resolved lazily.

    Returns:
        The frame with `Time_s` and `TrackStatus` merged on, or unchanged when the raw
        parquets are unavailable. Stint and weather columns remain retrospective.
        Decision projections use the attached observations for the cutoff.
    """
    if "GP_Name" not in df.columns:
        return df
    if "Time_s" in df.columns:
        stale = [
            key
            for key in (_STINT_CORRECTION_WINDOWS, _DECISION_WEATHER)
            if key in df.attrs and not _windows_for(df, key, year)
        ]
        if stale:
            df = df.copy(deep=False)
            for key in stale:
                df.attrs.pop(key)
        return df  # already augmented; do not merge twice

    root = data_root or (root_resolver() if root_resolver else _default_data_root())

    # A season whose artefact already carries ANY of the weather columns is never
    # re-derived: 2023 and 2024 take this exit by construction, so the restore cannot
    # silently disagree with the values the models were trained on (#782).
    #
    # `any`, not `all`, and the difference is not cosmetic: on a partial set the per-race
    # slice would carry all four names and the left-merge below would collide with the
    # ones already present, replacing `TrackTemp` with a `TrackTemp_x`/`TrackTemp_y` pair
    # that no consumer reads. No shipped artefact is partial today, so this is a latent
    # shape -- but it is the shape the guard itself contemplates, and corrupting is a
    # worse answer than declining.
    wants_weather = not any(column in df.columns for column in WEATHER_COLUMNS)

    frames = []
    corrections: list[pd.DataFrame] = []
    stint_windows = {}
    decision_weather = {}
    missing: list[str] = []
    for gp_name in df["GP_Name"].dropna().unique():
        race_dir = _raw_race_dir(root, year, str(gp_name))
        path = _resolve_within(race_dir / "laps.parquet", race_dir) if race_dir else None
        if path is None or not path.is_file():
            missing.append(str(gp_name))
            continue
        raw = pd.read_parquet(path)
        if not set(RAW_COLUMNS_TO_RESTORE).issubset(raw.columns):
            missing.append(str(gp_name))
            continue
        # Correct tyre-stint metadata the live-timing feed published wrong, BEFORE the
        # merge, because the repair needs `PitInTime` and only the raw frame carries it
        # (#790). It touches nothing on a healthy race. That was "a no-op for 69 of the 71
        # shipped races" while #790's NaN-block shape was the only one repaired; #988 added
        # the republished-age shape, which also fires on Melbourne 2025, so the count is
        # what the repair reports rather than a number written here.
        original = raw
        raw, stint_report = repair_tyre_stints(raw)
        if stint_report.changed_anything:
            corrections.append(_stint_corrections(original, raw, gp_name))
            windows = _stint_correction_windows(
                df, original, raw, gp_name, stint_report.drivers_touched
            )
            if windows:
                stint_windows[gp_name] = windows
        del original
        slice_ = raw[["Driver", "LapNumber", *RAW_COLUMNS_TO_RESTORE]].copy()
        slice_["GP_Name"] = gp_name
        race_weather = read_race_weather(path.parent)
        if race_weather is not None:
            decision_weather[gp_name] = _weather_by_driver(raw, race_weather)
        if wants_weather and race_weather is not None:
            # Aligned here rather than after the merge because N04 joined on the RAW
            # laps' session `Time` timedelta, and this is the last point where that
            # column still exists in its original form (#782).
            aligned = weather_for_race(raw, race_weather)
            for column in WEATHER_COLUMNS:
                slice_[column] = aligned[column].values
        # `Time` is a session-elapsed timedelta; the models were trained on seconds.
        slice_["Time"] = pd.to_timedelta(slice_["Time"]).dt.total_seconds()
        frames.append(slice_.rename(columns=RAW_COLUMNS_TO_RESTORE))

    if missing:
        logger.warning(
            "Raw laps unavailable for %d GP(s) in %d: %s: their laps keep the "
            "degraded behaviour (the overtake gap falls back to a lap-time delta)",
            len(missing),
            year,
            sorted(missing),
        )
    if not frames:
        return df

    augmented = df.merge(pd.concat(frames, ignore_index=True), on=_JOIN_KEYS, how="left")
    augmented = _apply_stint_corrections(augmented, corrections)
    if wants_weather:
        # N04's closing step, at N04's own placement. Note what it does NOT do: a race
        # whose weather parquet is missing keeps NaN temperatures but still reads
        # Rainfall 0 (dry). That is inherited from N04 on purpose, not a gap left open.
        augmented = normalise_rainfall(augmented)
        restored = int(augmented["TrackTemp"].notna().sum()) if "TrackTemp" in augmented else 0
        logger.info("Restored weather onto %d/%d laps of %d (#782)", restored, len(augmented), year)
    augmented.attrs.pop(_STINT_CORRECTION_WINDOWS, None)
    augmented.attrs.pop(_DECISION_WEATHER, None)
    if stint_windows:
        augmented.attrs[_STINT_CORRECTION_WINDOWS] = _SeasonWindows(year=year, races=stint_windows)
    if decision_weather:
        augmented.attrs[_DECISION_WEATHER] = _SeasonWindows(year=year, races=decision_weather)
    restored = int(augmented["Time_s"].notna().sum())
    logger.info(
        "Restored Time_s/TrackStatus onto %d/%d laps of %d from the raw parquets",
        restored,
        len(augmented),
        year,
    )
    return augmented
