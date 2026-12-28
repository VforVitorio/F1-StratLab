"""Prepare raw race data, strategy assets, and replay telemetry on a worker thread."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from src.f1_strat_manager.data_cache import RaceDataUnavailable as RaceDataUnavailable

if TYPE_CHECKING:  # pragma: no cover - import cycle only matters for typing
    from src.arcade.data import SessionData, SessionLoader

logger = logging.getLogger(__name__)

# What the user is told is happening, in the order it happens. The downloads go
# first because they are the steps that can fail on a missing race, and failing
# in 5 s beats failing after a telemetry build that takes minutes.
STAGE_RACE_DATA = "Preparing race data"
STAGE_STRATEGY_DATA = "Preparing race data and models"
STAGE_TEAM_RADIO = "Preparing team radio"
STAGE_TELEMETRY = "Loading telemetry"

ProgressFn = Callable[["PrepareProgress"], None]


@dataclass(frozen=True)
class PrepareProgress:
    """One step of the preparation, as the UI should show it.

    `index` is 1-based and `total` is fixed for the run, so a caller can render
    "2/3" without knowing which stages exist. `elapsed_s` is the time spent in
    THIS stage, which is the only honest progress available: the downloads go
    through `huggingface_hub`'s own tqdm and expose no callback, and the
    telemetry build reports nothing at all.
    """

    stage: str
    index: int
    total: int
    started_at: float = 0.0

    @property
    def label(self) -> str:
        return f"{self.stage}  ({self.index}/{self.total})"

    @property
    def done_fraction(self) -> float:
        """Share of the run FINISHED, which is the stages before this one.

        `index / total` would read 100% the moment the last stage starts, and
        the last stage is the telemetry build and it is minutes long, so the bar would sit full
        for the entire wait (#1116).
        """
        return (self.index - 1) / self.total

    def elapsed_s(self, now: float) -> float:
        """Seconds in this stage, counted by the caller's clock.

        A field would be frozen at whatever it held when the worker reported,
        which is zero: each stage reports once, at its start. The menu redraws
        sixty times a second and can count, and a number that climbs is the
        only thing on screen saying the window is alive rather than hung.
        """
        return max(0.0, now - self.started_at)


def race_stages(*, strategy_enabled: bool, with_radio: bool = False) -> tuple[str, ...]:
    """The stages this run will go through, so the UI can size itself up front.

    Strategy can use team radio when available. Prefetch includes it when
    requested explicitly, and a telemetry-only replay skips it.
    """
    if strategy_enabled:
        return (STAGE_STRATEGY_DATA, STAGE_TEAM_RADIO, STAGE_TELEMETRY)
    if with_radio:
        return (STAGE_RACE_DATA, STAGE_TEAM_RADIO, STAGE_TELEMETRY)
    return (STAGE_RACE_DATA, STAGE_TELEMETRY)


def prepare_race(
    year: int,
    round_: int,
    gp_name: str,
    *,
    strategy_enabled: bool,
    with_radio: bool = False,
    on_progress: ProgressFn | None = None,
    refresh: bool = False,
    loader: SessionLoader | None = None,
) -> SessionData:
    """Fetch what this race needs and return its loaded telemetry.

    Safe to call on a worker thread: it touches the filesystem and the network
    and returns a plain dataclass, with no GL object created anywhere. The
    caller builds `Track` and `F1ArcadeView` on the main thread from the result.

    By default a warm race reuses compatible replay telemetry. ``refresh``
    asks the loader to rebuild it while keeping the previous file until the
    replacement is complete. A supplied ``loader`` selects the replay cache.

    An explicit ``with_radio`` request fails if the corpus download fails.
    """
    from fastf1.exceptions import DataNotLoadedError

    from src.arcade.data import SessionLoader
    from src.f1_strat_manager.data_cache import (
        ensure_race,
        ensure_radio_corpus,
        ensure_strategy_data,
    )

    stages = race_stages(strategy_enabled=strategy_enabled, with_radio=with_radio)
    total = len(stages)

    def report(stage: str, started: float) -> None:
        if on_progress is None:
            return
        on_progress(
            PrepareProgress(
                stage=stage,
                index=stages.index(stage) + 1,
                total=total,
                started_at=started,
            )
        )

    started = time.monotonic()
    report(stages[0], started)
    if strategy_enabled:
        race_dir = ensure_strategy_data(year, gp_name, show_progress=False)
    else:
        race_dir = ensure_race(year, gp_name, show_progress=False)
        if not (race_dir / "laps.parquet").is_file():
            raise RaceDataUnavailable(f"Race data unavailable for {gp_name} {year}.")
    logger.info("Race data ready at %s (%.1fs)", race_dir, time.monotonic() - started)

    if strategy_enabled or with_radio:
        started = time.monotonic()
        report(STAGE_TEAM_RADIO, started)
        try:
            ensure_radio_corpus(year, gp_name, show_progress=False)
        except Exception as exc:
            if with_radio:
                raise
            logger.warning("Team radio unavailable for %s %d: %s", gp_name, year, exc)

    started = time.monotonic()
    report(STAGE_TELEMETRY, started)
    session_loader = loader if loader is not None else SessionLoader()
    try:
        session_data = session_loader.load(year, round_, gp_name, refresh=refresh)
    except DataNotLoadedError as exc:
        raise RaceDataUnavailable(
            f"{gp_name} {year}: telemetry unavailable. Check FastF1 sign-in or use a cached session."
        ) from exc
    logger.info(
        "Telemetry ready: %s %d, %d drivers, %d frames (%.1fs)",
        session_data.location or gp_name,
        year,
        len(session_data.frames_by_driver),
        session_data.total_frames,
        time.monotonic() - started,
    )
    return session_data
