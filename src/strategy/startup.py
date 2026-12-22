"""Prepare local strategy resources without constructing provider graphs or opening RAG."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pandas import DataFrame

    from src.nlp.radio_runner import RadioPipelineRunner

logger = logging.getLogger(__name__)


def load_radio(
    year: int,
    gp: str,
    laps_df: DataFrame,
    whisper_model: str,
    cancelled: Callable[[], bool] | None = None,
    *,
    playback_driver: str | None = None,
) -> RadioPipelineRunner | None:
    """Keep local race control and cached transcripts usable if audio download fails."""
    from src.f1_strat_manager.data_cache import ensure_radio_corpus, get_data_root
    from src.f1_strat_manager.gp_slugs import resolve_gp_slug
    from src.nlp.radio_runner import RadioPipelineRunner

    if cancelled and cancelled():
        return None
    root = get_data_root()
    folder = root / "processed" / "race_radios" / str(year) / resolve_gp_slug(gp)

    def has_tables() -> bool:
        return (folder / "radios.parquet").is_file() or (folder / "rcm.parquet").is_file()

    cached_only = False
    try:
        ensure_radio_corpus(year, gp, whisper_model=whisper_model)
    except Exception as exc:
        if not has_tables():
            raise
        cached_only = True
        logger.warning("Radio download failed, using local data: %s", exc)
    if not has_tables():
        raise FileNotFoundError(f"No radio or race control tables for {gp} {year}")
    if cancelled and cancelled():
        return None
    runner = RadioPipelineRunner(
        year=year,
        gp_name=gp,
        laps_df=laps_df,
        data_root=root,
        whisper_model_name=whisper_model,
        eager_transcribe=False,
        playback_driver=playback_driver,
    )
    if not cached_only:
        runner.prepare_transcripts(cancelled)
    return runner


def prewarm_models(profile: Literal["rich", "no-llm"], *, warm_nlp: bool) -> None:
    """Load local models in order. The CLI loads NLP before its live display starts.

    Arcade defers NLP to the first message. Provider graphs and the local
    regulation store stay lazy until inference routes to them.
    """
    from src.agents.pace_agent import _get_default_pace_agent

    _get_default_pace_agent()
    if warm_nlp:
        from src.agents.radio_agent import CFG

        _ = CFG.pipeline
    if profile == "no-llm":
        return

    from src.agents.pit_strategy_agent import _get_default_pit_agent
    from src.agents.race_situation_agent import _get_default_situation_agent
    from src.agents.tire_agent import _get_default_tire_agent

    _get_default_situation_agent()
    _get_default_pit_agent()
    _get_default_tire_agent()
