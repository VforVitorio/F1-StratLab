"""Prepare the local Arcade replay without starting a strategy thread."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from src.arcade.config import GP_TO_LOCATION
from src.f1_strat_manager.laps_augment import augment_featured_laps

if TYPE_CHECKING:
    from src.nlp.radio_runner import RadioPipelineRunner

logger = logging.getLogger(__name__)


def load_laps_df(year: int) -> pd.DataFrame | None:
    """Read featured laps from the shared cache and augment from that same root."""
    from src.f1_strat_manager.data_cache import get_data_root

    data_root = get_data_root()
    path = data_root / "processed" / f"laps_featured_{year}.parquet"
    if not path.exists():
        logger.error("Featured laps parquet missing: %s", path)
        return None
    return augment_featured_laps(pd.read_parquet(path), year, data_root=data_root)


def resolve_race_dir(year: int, gp: str) -> Path:
    """Prefer the recorded location, then its underscore spelling."""
    from src.f1_strat_manager.data_cache import get_data_root

    base = get_data_root() / "raw" / str(year)
    folder = GP_TO_LOCATION.get(gp, gp)
    candidate = base / folder
    if candidate.exists():
        return candidate
    alt = base / folder.replace(" ", "_")
    return alt if alt.exists() else candidate


def warmup_models() -> None:
    """Warm the existing singletons in order. Inference retries failed loads."""
    try:
        import src.arcade.strategy_pipeline  # noqa: F401
        from src.agents.pace_agent import _get_default_pace_agent
        from src.agents.pit_strategy_agent import _get_default_pit_agent
        from src.agents.race_situation_agent import _get_default_situation_agent
        from src.agents.tire_agent import _get_default_tire_agent

        _get_default_pace_agent()
        _get_default_tire_agent()
        _get_default_situation_agent()
        _get_default_pit_agent()
        logger.info("Strategy models warmed up")
    except Exception as exc:
        logger.warning("Warmup failed: %s. First lap will retry.", exc)


def load_radio_corpus(year: int, gp: str, laps_df: pd.DataFrame) -> RadioPipelineRunner | None:
    """Return no runner when optional radio data or its dependencies are unavailable."""
    try:
        from src.f1_strat_manager.data_cache import ensure_radio_corpus, get_data_root
        from src.nlp.radio_runner import RadioPipelineRunner

        ensure_radio_corpus(year, gp)
        runner = RadioPipelineRunner(
            year=year,
            gp_name=gp,
            laps_df=laps_df,
            data_root=get_data_root(),
            whisper_model_name="turbo",
            eager_transcribe=True,
        )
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
