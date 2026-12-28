"""
Race state manager: enforces the single-driver data boundary.

Our driver  → full telemetry: LapTime, Sector1/2/3, TyreLife, Compound,
              CompoundID, Stint, Position, SpeedI1/I2/FL/ST, FuelLoad
              (estimated), gap_to_leader, is_in_lap.

Rivals      → timing-screen only: Position, LapTime, Compound, TyreLife,
              SpeedST, gap_to_leader_s, interval_to_driver_s, is_pitting.

This mirrors what a real team strategy wall sees during a race and is the
critical architectural constraint: agents must never be given data that
would not be available from live timing in a real scenario.

Gap computation: uses the FastF1 ``Time`` column (session elapsed time at
end of each lap), identical to how N27 computes on-track gaps in the notebook
via ``(session.laps.Time_X - session.laps.Time_Y).total_seconds()``. This is
more accurate than cumulative LapTime sums under safety car bunching.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.f1_strat_manager.weather_restore import DECISION_WEATHER_COLUMNS, weather_for_decisions
from src.simulation.data_validation import validate_laps_df
from src.simulation.stint_history import stint_history_flags, stint_history_timeline

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_seconds(td: Any) -> float | None:
    """Convert a timedelta-like value (or NaT/NaN) to float seconds."""
    if td is None or (hasattr(pd, "isna") and pd.isna(td)):
        return None
    if hasattr(td, "total_seconds"):
        return round(td.total_seconds(), 3)
    try:
        return round(float(td), 3)
    except (TypeError, ValueError):
        return None


def _compute_session_times(laps_df: pd.DataFrame) -> pd.DataFrame:
    """Add ``session_time_s`` = session elapsed time in seconds per driver per lap.

    Uses the ``Time`` column (timedelta from session start to end of lap),
    which is the same value FastF1 uses internally for gap computation in
    ``session.laps``. This is more accurate than cumulative LapTime sums
    because it accounts for timing corrections and safety car bunching where
    cumulative sums diverge from actual on-track gaps.

    Also adds ``lap_time_s`` (float seconds for each individual lap) which is
    used by agents for pace analysis.

    Returns a copy of ``laps_df`` with both additional columns.
    """
    df = laps_df.copy()
    df["lap_time_s"] = df["LapTime"].apply(_to_seconds)
    df["session_time_s"] = df["Time"].apply(_to_seconds)
    return df


# ---------------------------------------------------------------------------
# Main class
# ---------------------------------------------------------------------------


class RaceStateManager:
    """Enforces the single-driver perspective architectural constraint.

    Pre-processes the full laps DataFrame into per-driver lookup tables and
    provides per-lap snapshots that respect the data boundary: rich telemetry
    for our driver, timing-screen-only data for every rival.

    The returned ``lap_state`` dict (from ``get_lap_state``) is the canonical
    format consumed by all seven agents (pace, tire, race_situation, radio,
    pit_strategy, rag, and the strategy orchestrator).

    Attributes:
        driver_code: Three-letter FIA driver code (e.g. ``"NOR"``).
        team:        Full team name as stored in the laps parquet.
        gp_name:     Grand Prix name for circuit-specific thresholds.
        year:        Season year.
        total_laps:  Maximum lap number in the loaded timing frame.
        scheduled_laps: Race distance supplied by the caller when known.
    """

    def __init__(
        self,
        laps_df: pd.DataFrame,
        driver_code: str,
        team: str,
        gp_name: str = "",
        year: int = 2025,
        *,
        scheduled_laps: int | None = None,
    ) -> None:
        """Pre-process laps into per-driver, per-lap lookup tables.

        Cumulative race times are computed once at construction so that
        ``get_lap_state`` calls are O(1) lookups rather than repeated scans.
        For a 57-lap race with 20 drivers the preprocessing takes < 50 ms.

        Args:
            laps_df:     Raw laps parquet loaded into a DataFrame. Must have
                         at minimum: Driver, LapNumber, LapTime, Position,
                         Compound, TyreLife columns.
            driver_code: Our driver's FIA three-letter code (e.g. ``"NOR"``).
            team:        Our driver's team name as it appears in the parquet.
            gp_name:     Grand Prix name used by circuit-aware agent thresholds.
            year:        Season year (used for session_meta only).
            scheduled_laps: Race distance known before the decision. Supply it when
                         the timing frame contains only part of the race.
        """
        self.driver_code = driver_code
        self.team = team
        self.gp_name = gp_name
        self.year = year
        if scheduled_laps is not None and scheduled_laps < 1:
            raise ValueError("scheduled_laps must be positive")
        self.scheduled_laps = scheduled_laps

        # Validate the schema contract here (not only in RaceReplayEngine) so a
        # missing required column fails loudly at construction from ANY caller -
        # the backend simulator and tests build RaceStateManager directly.
        validate_laps_df(laps_df, source=f"{gp_name or 'race'} {year} laps parquet")

        enriched = _compute_session_times(laps_df)

        self._all: pd.DataFrame = enriched
        self._driver: pd.DataFrame = enriched[enriched["Driver"] == driver_code].reset_index(
            drop=True
        )
        self._rivals: pd.DataFrame = enriched[enriched["Driver"] != driver_code].copy()

        self.total_laps: int = int(enriched["LapNumber"].max())

        # Leader's cumulative time per lap: used as the reference for all gap
        # calculations. Computed once to avoid repeated group operations.
        self._leader_cum: dict[int, float] = self._precompute_leader_times()

        # The lowest tyre age observed in the current stint through each lap.
        self._stint_baselines: dict[int, int] = self._precompute_stint_baselines()

        # Our driver's pit-in laps, so `laps_since_pit` is an O(1) lookup like the
        # rest of this class rather than a rescan per lap.
        self._pit_laps: tuple[int, ...] = self._precompute_pit_laps()

        # N04's Prev_LapTime, reconstructed for frames that do not carry it.
        # Precomputed for the same reason as the two above: get_driver_state is an
        # O(1) lookup and a per-lap rescan would break that promise.
        self._derived_prev_lap: dict[int, float] = self._precompute_prev_lap_times()
        self._derived_prev_speed_st: dict[int, float] = self._precompute_prev_speed_traps()

        # Art. 30.5(m) flags, one timeline per driver, built on first ask.
        # `get_lap_state` needs ours plus one per rival, and the per-lap helper
        # rescans the whole frame each time, so a lap cost about twenty full
        # scans: 2 ms became 18 ms, a 9x regression against the O(1) promise this
        # class makes above. Building each driver's whole timeline in one ordered
        # pass brings it back to 3.9 ms. Lazy per driver, because a caller asking
        # about three cars should not pay for twenty.
        self._stint_flags: dict[str, dict[int, dict[str, Any]]] = {}

        # One cached alignment and its input snapshot, including in-place corrections.
        self._weather_cache: tuple[pd.DataFrame, pd.DataFrame] | None = None

    def _precompute_pit_laps(self) -> tuple[int, ...]:
        """The lap numbers on which our driver entered the pit lane, ascending.

        ``PitInTime`` is the same signal N01 uses to build ``LapsSincePitStop`` and
        the same one ``green_flag_stops`` uses to define a real stop, so the three
        agree on what a pit lap is by construction rather than by coincidence.
        """
        if "PitInTime" not in self._driver.columns:
            return ()
        pit_rows = self._driver[self._driver["PitInTime"].notna()]
        return tuple(sorted(int(lap) for lap in pit_rows["LapNumber"].dropna()))

    def laps_since_pit(self, lap_number: int) -> int:
        """Laps completed since our driver's last pit stop, N01's definition exactly.

        N01 (``notebooks/data_engineering/N01_data_download.ipynb``, "3.
        LapsSincePitStop") builds the trained column as ``lap - max(pit laps strictly
        before lap)``, falling back to ``lap`` itself while the driver has not stopped.
        Reproduced here rather than approximated: recomputing that rule from the raw
        laps matches the featured parquet's column on **100.0%** of 2,851 laps across
        four 2025 races.

        WHY THIS EXISTS AT ALL. Inference used to pass ``TyreLife`` for this feature,
        which is a different quantity: the AGE OF THE TYRE SET, counting laps the set
        ran before this race. The two coincide only when the set was fitted at the last
        stop. Measured against the trained column on the same four races, ``TyreLife``
        reproduces it on 97.7% of laps at Lusail and **34.6%** at Melbourne, where two
        thirds of laps were fed the wrong number (#800).
        """
        earlier = [lap for lap in self._pit_laps if lap < lap_number]
        if not earlier:
            return int(lap_number)
        return int(lap_number - max(earlier))

    def _precompute_prev_lap_times(self) -> dict[int, float]:
        """Reconstruct N04's ``Prev_LapTime`` for a frame that has no such column.

        The featured parquet carries the column; the RAW per-race parquet this class
        is normally built from does not, and ``get_driver_state`` had no fallback.
        The pace agent then substituted ``90.0`` (``pace_agent.py``), and because
        ``_predict`` uses that value as an ANCHOR (the prediction is
        ``prev + delta``, with no NaN branch), every absolute lap-time prediction
        was pinned to 90 s regardless of circuit. Measured, the fallback fired on
        100% of laps on the replay path (#728).

        RECONSTRUCTION, NOT REINTERPRETATION
        ------------------------------------
        This applies N04's own transform rather than an equivalent-looking rule,
        because two details of it are load-bearing and neither is guessable:

        - the shift is grouped by ``Stint`` (N04 groups by
          ``['Year','GP_Name','DriverNumber','Stint']``, and the first three are
          constant for one driver in one race), so the first lap of a stint has no
          previous lap and stays unknown;
        - it runs AFTER ``filter_baseline_laps``: ``IsAccurate & ~Deleted &
          LapTime_s < 180 & LapNumber > 1``. So the previous lap is the previous
          SURVIVING one, not simply ``lap_number - 1``.

        That second point decides the whole helper. An out-lap is excluded by
        ``IsAccurate``, and it is not a rounding difference: measured at Lusail 2025,
        NOR's out-lap is 107.6 s against 85.3 s on the lap that follows it. Anchoring
        the lap after a stop on the out-lap would be **22 s wrong**, worse than the
        90.0 it replaces. The same filter is what keeps a Safety Car lap from
        becoming the anchor for a green one.

        A cross-stint fallback is wrong for the same measured reason, not merely on
        training-semantics grounds: the last lap of a stint is the in-lap, so it is
        slow in exactly the same way.

        Returns:
            ``{lap_number: previous lap time in seconds}``, holding only laps whose
            previous lap is known. An absent key means unknown, and the caller
            keeps that as ``None`` rather than inventing a number. An empty map is
            the honest result for a frame lacking the columns this needs.
        """
        return self._precompute_previous(column="_lap_time_s")

    def _precompute_prev_speed_traps(self) -> dict[int, float]:
        """The same reconstruction, for N04's ``Prev_SpeedST``.

        N04 builds every ``Prev_*`` column in one loop over the SAME grouped shift
        (`.nb_py/N04_feature_engineering.py:389-392`), so the previous speed trap obeys
        the identical rule as the previous lap time: same stint grouping, same survivor
        filter. #435 restored ``Prev_LapTime`` through this machinery and left its
        siblings alone, and the pace agent went on feeding the CURRENT lap's trap where
        training had the previous one.

        Sharing the helper is the point rather than an economy: two reconstructions of
        one transform is how the pair drifts apart the next time either is corrected.
        """
        return self._precompute_previous(column="SpeedST")

    def _precompute_previous(self, column: str) -> dict[int, float]:
        """``{lap_number: the previous SURVIVING lap's value}`` for one N04 ``Prev_`` column.

        Kept private and column-parametric because the survivor filter, not the shift, is
        what makes this correct, and it is identical for every such column.
        """
        needed = {"LapNumber", "LapTime", "Stint"}
        if self._driver.empty or not needed <= set(self._driver.columns):
            return {}

        laps = self._driver.copy()
        laps["_lap_time_s"] = laps["LapTime"].map(_to_seconds)
        if column not in laps.columns:
            return {}

        # N04's filter_baseline_laps, term for term. IsAccurate and Deleted are
        # FastF1 quality flags absent from some hand-built frames, so a missing
        # column is treated as "nothing excluded" rather than excluding everything.
        surviving = laps["_lap_time_s"].notna() & (laps["_lap_time_s"] < 180)
        surviving &= laps["LapNumber"] > 1
        if "IsAccurate" in laps.columns:
            surviving &= laps["IsAccurate"].fillna(False).astype(bool)
        if "Deleted" in laps.columns:
            surviving &= ~laps["Deleted"].fillna(False).astype(bool)

        ordered = laps[surviving].sort_values("LapNumber")
        if ordered.empty:
            return {}

        previous = ordered.groupby("Stint", sort=False)[column].shift(1)
        return {
            int(lap): float(value)
            for lap, value in zip(ordered["LapNumber"], previous, strict=True)
            if pd.notna(value)
        }

    def _precompute_stint_baselines(self) -> dict[int, int]:
        """Return the running minimum tyre age by lap for N06's fuel effect.

        N06 measures fuel effect from the difference between the current tyre age
        and the stint minimum (#446). A lower age can update the baseline from the
        lap where it was observed. Until the first valid age the baseline is unknown.
        """
        if "Stint" not in self._driver.columns:
            return {}

        rows = self._driver[["LapNumber", "Stint", "TyreLife"]]
        rows = rows.drop_duplicates("LapNumber").dropna(subset=["LapNumber", "Stint"])
        rows = rows.sort_values("LapNumber")
        minimum_by_stint: dict[int, int] = {}
        baselines: dict[int, int] = {}
        for lap, stint, tyre_life in rows.itertuples(index=False, name=None):
            stint = int(stint)
            if pd.notna(tyre_life):
                age = int(tyre_life)
                minimum_by_stint[stint] = min(age, minimum_by_stint.get(stint, age))
            if stint in minimum_by_stint:
                baselines[int(lap)] = minimum_by_stint[stint]
        return baselines

    def _precompute_leader_times(self) -> dict[int, float]:
        """Return the race leader's session elapsed time at the end of each lap.

        Uses the driver in Position=1 for each lap. Falls back to the minimum
        session_time_s across all drivers when Position data is missing (e.g.
        laps 1-2 during a standing start when timing feeds lag). The leader
        always has the smallest session elapsed time at any given lap because
        they crossed the finish line earliest.
        """
        leader_times: dict[int, float] = {}
        for lap in range(1, self.total_laps + 1):
            lap_rows = self._all[self._all["LapNumber"] == lap]
            pos1 = lap_rows[lap_rows["Position"] == 1.0]
            if not pos1.empty and pos1["session_time_s"].notna().any():
                leader_times[lap] = float(pos1["session_time_s"].iloc[0])
            else:
                # Fallback: minimum session time = car that crossed the line first
                valid = lap_rows["session_time_s"].dropna()
                if not valid.empty:
                    leader_times[lap] = float(valid.min())
        return leader_times

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get_driver_state(self, lap_number: int) -> dict[str, Any]:
        """Full telemetry snapshot for our driver at the end of ``lap_number``.

        Returns all data that would be available from the car's data link and
        the pit wall timing screen: all sector times, speed trap readings, tyre
        state, fuel estimate, track status, and gap to the leader.

        Returns an empty dict when the driver did not complete that lap
        (retirement, DNF, or lap_number out of range). Callers must handle
        this gracefully: agents should treat an empty driver state as a
        race-ended signal.

        Args:
            lap_number: 1-indexed lap number to retrieve.
        """
        row = self._driver[self._driver["LapNumber"] == lap_number]
        if row.empty:
            return {}

        r = row.iloc[0]

        leader_cum = self._leader_cum.get(lap_number)
        driver_cum = r.get("session_time_s")

        if (
            driver_cum is not None
            and leader_cum is not None
            and pd.notna(driver_cum)
            and pd.notna(leader_cum)
        ):
            gap_to_leader: float | None = round(float(driver_cum) - float(leader_cum), 3)
        else:
            gap_to_leader = None

        if self.scheduled_laps is not None:
            fuel_load = round(max(0.0, 1 - lap_number / self.scheduled_laps), 4)
        else:
            fuel_load = float(r["FuelLoad"]) if pd.notna(r.get("FuelLoad")) else None

        return {
            "driver": self.driver_code,
            "team": self.team,
            "lap_number": int(lap_number),
            # --- Timing ---
            "lap_time_s": _to_seconds(r.get("LapTime")),
            # The featured parquet's own previous-lap time (N04's Prev_LapTime
            # column), NOT this lap's lap_time_s reused as a stand-in. The pace
            # agent used to default prev_lap_time to the CURRENT lap's time
            # (`d.get('lap_time_s') or 90.0`), which fed its own most recent
            # prediction back in as the "previous" lap and made pace
            # self-fulfilling (#435). ``.get`` (not indexing) so a laps_df built
            # without this optional column returns None here rather than raising,
            # same as every other optional column read via ``r.get(...)`` below.
            # NaN (no earlier lap, e.g. the first lap of a stint) -> None, same
            # handling as every other timing field in this method.
            #
            # Falls back to the reconstruction when the column is absent OR its
            # value is NaN. Both, deliberately: `Series.get` returns a stored NaN
            # rather than the default, so a column-presence test alone would leave
            # the RAW frame (which has no such column at all) on 90.0 forever,
            # and that is exactly the state #728 found (the fallback fired on 100%
            # of laps). See _precompute_prev_lap_times for why a reconstruction is
            # not simply `lap_number - 1`.
            "prev_lap_time": (
                _to_seconds(r.get("Prev_LapTime"))
                if pd.notna(r.get("Prev_LapTime"))
                else self._derived_prev_lap.get(int(lap_number))
            ),
            "sector1_s": _to_seconds(r.get("Sector1Time")),
            "sector2_s": _to_seconds(r.get("Sector2Time")),
            "sector3_s": _to_seconds(r.get("Sector3Time")),
            # --- Position & gap ---
            "position": int(r["Position"]) if pd.notna(r.get("Position")) else None,
            "gap_to_leader_s": gap_to_leader,
            # --- Tyre ---
            "compound": str(r.get("Compound", "")),
            "compound_id": int(r["CompoundID"]) if pd.notna(r.get("CompoundID")) else None,
            "tyre_life": int(r["TyreLife"]) if pd.notna(r.get("TyreLife")) else None,
            # NOT the same quantity as tyre_life, which is the AGE OF THE SET and counts
            # laps run before this race. Emitted separately because inference used to
            # pass tyre_life for N06's LapsSincePitStop and the two only coincide when
            # the set was fitted at the last stop (#800).
            "laps_since_pit": self.laps_since_pit(int(lap_number)),
            "stint": int(r["Stint"]) if pd.notna(r.get("Stint")) else None,
            # Lowest tyre age observed in this stint through this lap.
            # Driver-only on purpose: the pace model runs on our car, and rivals stay
            # timing-screen-only per the single-driver boundary (#446).
            "stint_baseline_tyre_life": self._stint_baselines.get(lap_number),
            "fresh_tyre": bool(r.get("FreshTyre", False)),
            # N06 trains on DriverNumber as a real feature (car numbers 1-81; 0 never
            # occurs). Nothing emitted it, so `pace_agent.run_from_state` fell back to
            # `or 0` on every replay lap: a constant outside the trained vocabulary,
            # and a findable one, since 0 sorts below every real car number and sends
            # each DriverNumber split down its left branch (W-F2). The value is right
            # here in the row. None rather than 0 when it is genuinely missing, so the
            # absence stays an absence.
            "driver_number": int(r["DriverNumber"]) if pd.notna(r.get("DriverNumber")) else None,
            # --- Speed traps (all four sensor points) ---
            "speed_i1": float(r["SpeedI1"]) if pd.notna(r.get("SpeedI1")) else None,
            "speed_i2": float(r["SpeedI2"]) if pd.notna(r.get("SpeedI2")) else None,
            "speed_fl": float(r["SpeedFL"]) if pd.notna(r.get("SpeedFL")) else None,
            "speed_st": float(r["SpeedST"]) if pd.notna(r.get("SpeedST")) else None,
            # N04's Prev_SpeedST, emitted for exactly the reason prev_lap_time above is:
            # the pace agent had no previous trap to read, so it served THIS lap's
            # (`d.get('speed_st') or 300.0`) into a feature trained on the preceding
            # one. Same producer, same rule, same None-means-unknown convention: the
            # first lap of a stint genuinely has no predecessor and says so.
            "prev_speed_st": (
                float(r["Prev_SpeedST"])
                if pd.notna(r.get("Prev_SpeedST"))
                else self._derived_prev_speed_st.get(int(lap_number))
            ),
            # --- Fuel (linear depletion estimate) ---
            "fuel_load": fuel_load,
            # --- Track & pit state ---
            "track_status": str(r.get("TrackStatus", "")),
            "is_in_lap": bool(pd.notna(r.get("PitInTime"))),
            "is_out_lap": bool(pd.notna(r.get("PitOutTime"))),
        }

    def get_rival_states(self, lap_number: int) -> list[dict[str, Any]]:
        """Timing-screen-only view of all rivals at end of ``lap_number``.

        Mirrors exactly what a strategy engineer sees on the live timing
        monitor: position, gap to leader, interval to our car, lap time, tyre
        compound and age, and the final speed trap reading. No sector times,
        no fuel data, no detailed speed readings beyond SpeedST.

        ``interval_to_driver_s``: session elapsed time of the rival minus our
        driver's. **Negative → the rival is ahead of us** (they reached the end
        of this lap earlier, so less race time has elapsed for them). Positive
        → we are ahead of them. Verified on Lusail 2025 lap 20: PIA leading,
        every car behind reports a positive interval (NOR +3.578 s).

        Returns a list sorted by Position (ascending). A rival with no position
        that lap keeps ``position=None`` and sorts to the back through a local
        ``99`` placeholder. The placeholder is confined to the sort key on
        purpose: it never enters the emitted dict, so no consumer can look up a
        car "at position 99" and find one. Defaulting an unknown position to a
        number the code also searches by is the #428 bug.

        Args:
            lap_number: 1-indexed lap number to retrieve.
        """
        driver_row = self._driver[self._driver["LapNumber"] == lap_number]
        driver_cum: float | None = (
            driver_row.iloc[0].get("session_time_s") if not driver_row.empty else None
        )
        if driver_cum is not None and pd.isna(driver_cum):
            driver_cum = None

        leader_cum = self._leader_cum.get(lap_number)

        rival_rows = self._rivals[self._rivals["LapNumber"] == lap_number]
        states: list[dict[str, Any]] = []

        for _, r in rival_rows.iterrows():
            rival_cum = r.get("session_time_s")
            if rival_cum is not None and pd.isna(rival_cum):
                rival_cum = None

            gap_to_leader: float | None = (
                round(float(rival_cum) - float(leader_cum), 3)
                if rival_cum is not None and leader_cum is not None
                else None
            )
            interval_to_driver: float | None = (
                round(float(rival_cum) - float(driver_cum), 3)
                if rival_cum is not None and driver_cum is not None
                else None
            )

            states.append(
                {
                    "driver": str(r.get("Driver", "")),
                    "team": str(r.get("Team", "")),
                    "position": int(r["Position"]) if pd.notna(r.get("Position")) else None,
                    "lap_time_s": _to_seconds(r.get("LapTime")),
                    "compound": str(r.get("Compound", "")),
                    "tyre_life": int(r["TyreLife"]) if pd.notna(r.get("TyreLife")) else None,
                    "stint": int(r["Stint"]) if pd.notna(r.get("Stint")) else None,
                    "speed_st": float(r["SpeedST"]) if pd.notna(r.get("SpeedST")) else None,
                    "gap_to_leader_s": gap_to_leader,
                    "interval_to_driver_s": interval_to_driver,
                    "is_pitting": bool(pd.notna(r.get("PitInTime"))),
                }
            )

        return sorted(states, key=lambda s: s["position"] or 99)

    def _align_weather(self, samples: pd.DataFrame) -> pd.DataFrame:
        aligned = weather_for_decisions(self._driver, samples)
        if {"Time", "TrackTemp"} <= set(samples.columns):
            timed = samples.dropna(subset=["Time"])
            if not timed.empty:
                first_time = timed["Time"].min()
                first_temp = timed.loc[timed["Time"].eq(first_time), "TrackTemp"].iloc[-1]
                # N14 uses the change from the first observed track temperature.
                start = pd.Series(first_temp, index=self._driver.index)
                aligned["TrackTempStart"] = start.where(self._driver["Time"].ge(first_time))
        return aligned

    def _weather_for_lap(self, row_index: int, weather_df: pd.DataFrame) -> pd.Series:
        """Reuse the alignment only while the relevant readings and times agree."""
        columns = weather_df.columns.isin(("Time", *DECISION_WEATHER_COLUMNS))
        samples = weather_df.loc[:, columns]
        cache = self._weather_cache
        if cache is None or not cache[0].equals(samples):
            snapshot = samples.copy()
            cache = (snapshot, self._align_weather(snapshot))
            self._weather_cache = cache
        return cache[1].loc[row_index]

    def get_weather_state(
        self,
        lap_number: int,
        weather_df: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """Return the latest reading available at our driver's lap-end time.

        Track status comes from the laps frame. Raw weather samples supply the
        other readings, which stay unknown before the first sample or when
        the driver has no timing row for the requested lap.
        """
        row = self._driver[self._driver["LapNumber"] == lap_number]
        track_status = str(row.iloc[0]["TrackStatus"]) if not row.empty else ""
        if weather_df is None:
            return {"track_status": track_status}

        sample = (
            self._weather_for_lap(row.index[0], weather_df)
            if not row.empty
            else pd.Series(dtype="float64")
        )
        return {
            "track_status": track_status,
            "air_temp": float(sample["AirTemp"]) if pd.notna(sample.get("AirTemp")) else None,
            "track_temp": float(sample["TrackTemp"]) if pd.notna(sample.get("TrackTemp")) else None,
            "humidity": float(sample["Humidity"]) if pd.notna(sample.get("Humidity")) else None,
            "wind_speed": float(sample["WindSpeed"]) if pd.notna(sample.get("WindSpeed")) else None,
            "rainfall": bool(sample["Rainfall"]) if pd.notna(sample.get("Rainfall")) else None,
            "track_temp_start": (
                float(sample["TrackTempStart"]) if pd.notna(sample.get("TrackTempStart")) else None
            ),
        }

    def get_session_meta(self) -> dict[str, Any]:
        """Static metadata about the race session.

        Does not change lap by lap. Agents use ``gp_name`` to look up
        circuit-specific thresholds (SC probability, cliff laps, undercut
        window). The orchestrator uses the scheduled distance when available.
        Existing complete-race callers can use the observed distance.
        """
        return {
            "gp_name": self.gp_name,
            "year": self.year,
            "driver": self.driver_code,
            "team": self.team,
            "total_laps": self.scheduled_laps
            if self.scheduled_laps is not None
            else self.total_laps,
        }

    def get_stint_flags(
        self,
        lap_number: int,
        driver_code: str | None = None,
    ) -> dict[str, Any]:
        """Art. 30.5(m) facts for one driver up to ``lap_number``.

        Defaults to our driver; pass a rival's code for their view. Exposing
        this for rivals does not break the single-driver boundary: stint counts
        and compound history are timing-screen knowledge on any real pit wall.

        Added for the MC projection redesign (#552). Nothing in
        ``get_lap_state`` consumes it yet, so every emitted payload is
        unchanged; the projection engine picks it up when the MC learns to
        read race context (#555, #556).
        """
        code = driver_code or self.driver_code
        timeline = self._stint_timeline(code)
        flags = timeline.get(lap_number)
        if flags is not None:
            return flags

        # No row for that lap: the featured frame drops laps run under a Safety
        # Car, so read the most recent earlier lap instead of reporting nothing.
        # Compound history only ever grows, so the last known state is still the
        # truth about what has been used. It just may be missing a newer stint.
        earlier = [lap for lap in timeline if lap < lap_number]
        if earlier:
            return timeline[max(earlier)]
        return stint_history_flags(self._all, code, lap_number)

    def _stint_timeline(self, driver_code: str) -> dict[int, dict[str, Any]]:
        """Per-driver flag timeline, built once per driver and cached.

        Built lazily rather than for the whole grid upfront: a caller that asks
        about three drivers should not pay for twenty.
        """
        cached = self._stint_flags.get(driver_code)
        if cached is None:
            cached = stint_history_timeline(self._all, driver_code)
            self._stint_flags[driver_code] = cached
        return cached

    def get_lap_state(
        self,
        lap_number: int,
        weather_df: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """Merged dict consumed by all agents for ``lap_number``.

        This is the canonical format passed into every agent's
        ``run_*_agent()`` call. The schema is always stable: the six
        top-level keys (``driver``, ``rivals``, ``weather``,
        ``session_meta``, ``stint_flags``, ``rival_stop_pending``) are always
        present, even if some contain empty dicts or empty lists (e.g. after a DNF).

        Args:
            lap_number:  1-indexed lap number to emit (1 … total_laps).
            weather_df:  Optional weather DataFrame. When None, only
                         ``TrackStatus`` from the laps parquet is included
                         in the weather dict.

        Returns:
            ::

                {
                    "lap_number":   int,
                    "driver":       dict,   # full telemetry: see get_driver_state
                    "rivals":       list,   # timing-only: see get_rival_states
                    "weather":      dict,   # see get_weather_state
                    "session_meta": dict,   # see get_session_meta
                    "stint_flags":  dict,   # Art. 30.5(m) facts for our driver
                    "rival_stop_pending": dict,  # {driver: bool|None} per rival
                }
        """
        rivals = self.get_rival_states(lap_number)
        return {
            "lap_number": lap_number,
            "driver": self.get_driver_state(lap_number),
            "rivals": rivals,
            "weather": self.get_weather_state(lap_number, weather_df),
            "session_meta": self.get_session_meta(),
            # Art. 30.5(m) state for us and for every rival on track. The decision
            # layer needs both sides: our own pending stop is what makes staying
            # out a deferral rather than a saving, and a rival who still owes a
            # stop is no threat to us, because they will pay the same price later.
            # Emitted here rather than fetched separately so the four surfaces
            # cannot drift on how they ask for it.
            "stint_flags": self.get_stint_flags(lap_number),
            "rival_stop_pending": {
                rival["driver"]: self.get_stint_flags(lap_number, rival["driver"])[
                    "mandatory_stop_pending"
                ]
                for rival in rivals
                if rival.get("driver")
            },
        }
