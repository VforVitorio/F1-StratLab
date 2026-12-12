"""Select and attach radio and race-control messages for one CLI run."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from src.nlp.rcm_state import RaceControlStateTracker

if TYPE_CHECKING:
    from argparse import Namespace

    from pandas import DataFrame
    from rich.console import Console

    from src.agents.strategy_orchestrator import RaceState
    from src.nlp.radio_runner import RadioPipelineRunner


_RADIO_POOL: dict[str, list[str]] = {
    "box": [
        "Box box box. Tyres are completely gone.",
        "Box this lap, we're losing too much time.",
        "Come in, come in. The window is open.",
    ],
    "push": [
        "Push now, push push push!",
        "Go go go, gap is closing!",
        "Lap time, lap time! Everything you've got.",
    ],
    "manage": [
        "Tyres, tyres. Watch the degradation.",
        "Understood, just manage to the end.",
        "Keep it consistent, no heroics.",
    ],
    "info": [
        "Copy that, understood.",
        "What's the gap to the car behind?",
        "Careful of traffic in the last sector.",
        "Box? Box? Negative, stay out.",
    ],
    "problem": [
        "I've got a vibration on the rear-left.",
        "Something feels wrong with the balance.",
        "Flat spot, I have a flat spot!",
    ],
}

_RCM_POOL: list[dict] = [
    {
        "message": "TRACK LIMITS AT TURN 12 — NOTED",
        "flag": "YELLOW",
        "category": "Track Limits",
        "scope": "Track",
    },
    {"message": "YELLOW FLAG SECTOR 2", "flag": "YELLOW", "category": "Flag", "scope": "Sector"},
    {
        "message": "VSC ENDING — SAFETY CAR IN THIS LAP",
        "flag": "SAFETY CAR",
        "category": "SafetyCar",
        "scope": "Track",
    },
    {"message": "DRS ENABLED", "flag": "GREEN", "category": "DRS", "scope": "Track"},
    {
        "message": "INCIDENT UNDER INVESTIGATION",
        "flag": "YELLOW",
        "category": "Other",
        "scope": "Driver",
    },
]


def _generate_radio_event(
    lap_num: int,
    driver: str,
    compound: str,
    tyre_life: int,
    position: int,
    gap_ahead: float,
) -> dict:
    """Return a context-aware simulated radio message dict."""
    if compound in ("SOFT", "MEDIUM") and tyre_life > 22:
        intent = "box"
    elif 0 < gap_ahead < 1.0:
        intent = "push"
    elif position == 1:
        intent = "manage"
    elif random.random() < 0.15:
        intent = "problem"
    else:
        intent = random.choice(["info", "manage"])
    return {
        "driver": driver,
        "lap": lap_num,
        "text": random.choice(_RADIO_POOL[intent]),
        "timestamp": None,
    }


def _generate_rcm_event(lap_num: int) -> dict | None:
    """Return a random RCM event (30 % chance when called) or None."""
    if random.random() > 0.3:
        return None
    evt = dict(random.choice(_RCM_POOL))
    evt["lap"] = lap_num
    evt["racing_number"] = None
    return evt


def _load_corpus(
    args: Namespace, laps_df: DataFrame, console: Console
) -> RadioPipelineRunner | None:
    try:
        from src.f1_strat_manager.data_cache import ensure_radio_corpus, get_data_root
        from src.nlp.radio_runner import RadioPipelineRunner

        ensure_radio_corpus(args.year, args.gp_name)
        with console.status(
            f"[dim]Loading radio corpus + Whisper {args.whisper_model}…[/dim]",
            spinner="dots",
        ):
            corpus = RadioPipelineRunner(
                year=args.year,
                gp_name=args.gp_name,
                laps_df=laps_df,
                data_root=get_data_root(),
                whisper_model_name=args.whisper_model,
                eager_transcribe=True,
            )
        console.print(
            f"[dim]radio corpus  : {corpus.total_radios()} radios + "
            f"{corpus.total_rcms()} rcms loaded for {corpus.slug}[/dim]"
        )
    except Exception as exc:
        # Corpus setup can fail in optional imports, cache I/O or transcription.
        console.print(
            f"[yellow]radio corpus unavailable ({exc.__class__.__name__}: "
            f"{exc}) — falling back to synthetic --radio-every[/yellow]"
        )
        return None
    return corpus


class RadioSession:
    """Hold the selected corpus and persistent race-control state for one run."""

    def __init__(self, args: Namespace, laps_df: DataFrame, console: Console) -> None:
        self._driver = args.driver
        self._cadence = args.radio_every
        self._corpus = None if args.no_real_radios else _load_corpus(args, laps_df, console)
        self._tracker = RaceControlStateTracker()

    @property
    def corpus_counts(self) -> tuple[int, int] | None:
        """Return radio and RCM totals for the run banner and digest."""
        if self._corpus is None:
            return None
        return self._corpus.total_radios(), self._corpus.total_rcms()

    def apply_to_lap(
        self,
        state: RaceState,
        *,
        lap_num: int,
        compound: str,
        tyre_life: int,
        position: int,
        gap_ahead: float,
    ) -> None:
        """Attach messages to an eligible lap before its shared inference call."""
        radios, rcms = [], []
        sim_radio = sim_rcm = None
        if self._corpus is not None:
            radios, rcms = self._corpus.radios_for_lap(lap_num)
        elif self._cadence and self._cadence > 0 and lap_num % self._cadence == 0:
            sim_radio = _generate_radio_event(
                lap_num, self._driver, compound, tyre_life, position, gap_ahead
            )
            sim_rcm = _generate_rcm_event(lap_num)

        try:
            if radios:
                state.radio_msgs.extend(radios)
            if rcms:
                state.rcm_events.extend(rcms)
            # Only corpus messages may update the persistent tracker.
            self._tracker.ingest(lap_num, rcms)
            if self._tracker.should_inject(lap_num):
                state.rcm_events.append(self._tracker.synthetic_event())
            if sim_radio:
                state.radio_msgs.append(sim_radio)
            if sim_rcm:
                state.rcm_events.append(sim_rcm)
        except (AttributeError, TypeError):
            # Match the PMV guard for state without mutable event buffers.
            return
