"""Local replay inputs shared by the direct specialists and cadence tests."""

from copy import deepcopy
from itertools import islice
from pathlib import Path

import pandas as pd
import pytest

DATA = Path(__file__).resolve().parents[2] / "data"
RACE = DATA / "raw/2025/Lusail"
FEATURED = DATA / "processed/laps_featured_2025.parquet"
HAS_REPLAY = (RACE / "laps.parquet").exists() and FEATURED.exists()


@pytest.fixture(scope="session")
def lusail_replay_inputs():
    if not HAS_REPLAY:
        pytest.skip("requires local Lusail replay data")

    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.scoping import _scope_laps_to_gp

    replay = RaceReplayEngine(RACE, driver_code="NOR", team="McLaren", interval_seconds=0)
    states = list(islice(replay.replay(), 18))
    featured = augment_featured_laps(pd.read_parquet(FEATURED), 2025)
    return states, _scope_laps_to_gp(featured, states[11])


@pytest.fixture(scope="module")
def replay_laps(lusail_replay_inputs):
    states, laps = lusail_replay_inputs
    return deepcopy(states), laps.copy()
