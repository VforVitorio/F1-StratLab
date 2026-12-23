"""Prepare the local Arcade replay without starting a strategy thread."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from src.arcade.config import GP_TO_LOCATION
from src.f1_strat_manager.laps_augment import augment_featured_laps
from src.f1_strat_manager.profiles import Profile, replay_profile
from src.strategy import startup

if TYPE_CHECKING:
    from src.nlp.radio_runner import RadioPipelineRunner

logger = logging.getLogger(__name__)


def featured_path(year: int) -> Path:
    """Locate the season input before announcing the replay."""
    from src.f1_strat_manager.data_cache import get_data_root

    data_root = get_data_root()
    return data_root / "processed" / f"laps_featured_{year}.parquet"


def load_laps_df(year: int) -> pd.DataFrame:
    """Read and augment the season on a private frame."""
    path = featured_path(year)
    return augment_featured_laps(pd.read_parquet(path), year, data_root=path.parent.parent)


def resolve_race_dir(year: int, gp: str) -> Path:
    """Read the same race directory that the launch worker prepared."""
    from src.f1_strat_manager.data_cache import STRATEGY_YEAR, get_data_root, get_strategy_race_dir

    location = GP_TO_LOCATION.get(gp, gp)
    if year == STRATEGY_YEAR:
        return get_strategy_race_dir(year, location)

    base = get_data_root() / "raw" / str(year)
    candidate = base / location
    if candidate.exists():
        return candidate
    alt = base / location.replace(" ", "_")
    return alt if alt.exists() else candidate


def _warm_models(profile: Profile) -> None:
    try:
        # Import the engine on the connector thread, before the first eligible lap.
        import src.arcade.strategy_pipeline  # noqa: F401

        if profile != "no-llm" and os.getenv("F1_STRAT_COMPUTE_WARMUP") == "1":
            startup.prewarm_models(profile, warm_nlp=False, compute=True)
        else:
            startup.prewarm_models(profile, warm_nlp=False)
    except Exception as exc:
        logger.warning("Warmup failed: %s. First lap will retry.", exc)


def prepare_laps(year: int, *, no_llm: bool) -> pd.DataFrame:
    """Overlap season I/O with model loading. Only the connector touches model state."""
    profile = replay_profile(no_llm=no_llm)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="arcade-laps") as pool:
        try:
            laps = pool.submit(load_laps_df, year)
        except RuntimeError as exc:
            logger.warning("Loading laps sequentially: %s", exc)
            frame = load_laps_df(year)
            _warm_models(profile)
            return frame
        _warm_models(profile)
        return laps.result()


def load_radio_corpus(
    year: int,
    gp: str,
    laps_df: pd.DataFrame,
    cancelled: Callable[[], bool],
    playback_driver: str | None = None,
) -> RadioPipelineRunner | None:
    """Return no runner when optional radio data or its dependencies are unavailable."""
    try:
        runner = startup.load_radio(
            year, gp, laps_df, "turbo", cancelled, playback_driver=playback_driver
        )
        if runner is None:
            return None
        logger.info(
            "Radio corpus loaded: %d radios + %d rcms (%s)",
            runner.total_radios(),
            runner.total_rcms(),
            runner.slug,
        )
        return runner
    except Exception as exc:
        logger.warning(
            "Radio corpus load failed (%s: %s). Continuing without radios.", type(exc).__name__, exc
        )
        return None
