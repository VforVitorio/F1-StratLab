"""Load validated strategy CLI data and prepare a single race replay."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.f1_strat_manager.gp_slugs import canonical_gp_name
from src.f1_strat_manager.laps_augment import augment_featured_laps
from src.simulation.replay_engine import RaceReplayEngine

_TYRE_ALLOCATION_PATH = Path(__file__).resolve().parents[2] / "data" / "tire_compounds_by_race.json"


@dataclass(frozen=True)
class RaceData:
    """Hold the augmented laps, replay, inclusive lap bounds and dry tyre labels."""

    laps_df: pd.DataFrame
    replay: RaceReplayEngine
    lap_start: int
    lap_end: int
    tyre_allocation: dict[str, str]


def _load_tyre_allocation(year: int, gp_name: str) -> dict[str, str]:
    try:
        allocation = json.loads(_TYRE_ALLOCATION_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return allocation.get(str(year), {}).get(canonical_gp_name(gp_name), {})


def load_race_data(
    *,
    race_dir: Path,
    featured_path: Path,
    year: int,
    driver: str,
    team: str,
    interval_seconds: float,
    lap_range: tuple[int, int] | None = None,
) -> RaceData:
    """Prepare a replay using the preflight paths, canonical names and parsed range.

    Replay reads the checked race directory. Featured augmentation uses the same
    season data root as the PMV, including its configured data root override.
    With no range, the bounds cover the whole replay, including laps after a DNF.
    """
    tyre_allocation = _load_tyre_allocation(year, race_dir.name)
    featured_laps = pd.read_parquet(featured_path)
    laps_df = augment_featured_laps(featured_laps, year)
    replay = RaceReplayEngine(race_dir, driver, team, interval_seconds=interval_seconds)
    lap_start, lap_end = lap_range if lap_range is not None else (1, replay.total_laps)
    race = RaceData(laps_df, replay, lap_start, lap_end, tyre_allocation)
    return race
