"""Radio and race-control context for one Arcade replay."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.nlp.rcm_state import RaceControlStateTracker

if TYPE_CHECKING:
    from src.nlp.radio_runner import RadioPipelineRunner

logger = logging.getLogger(__name__)
LapContext = tuple[list[dict], list[dict]]


class ReplayContext:
    """Keep Safety Car state across laps, including laps skipped by inference."""

    def __init__(self, runner: RadioPipelineRunner | None) -> None:
        self._radio_runner = runner
        self._sc_tracker = RaceControlStateTracker()

    @property
    def sc_active(self) -> bool:
        return self._sc_tracker.sc_active

    def collect(self, lap_num: int) -> LapContext:
        """Read this lap's radio context and advance the RCM tracker once."""
        radio_msgs: list[dict] = []
        rcm_events: list[dict] = []
        if self._radio_runner is not None:
            try:
                radio_msgs, rcm_events = self._radio_runner.radios_for_lap(lap_num)
            except (KeyError, ValueError, TypeError) as exc:
                # A malformed lap or missing corpus column must not end the run.
                logger.debug("radios_for_lap(%d) failed: %s", lap_num, exc)

        self._sc_tracker.ingest(lap_num, rcm_events)
        if self._sc_tracker.should_inject(lap_num):
            rcm_events.append(self._sc_tracker.synthetic_event())
        return radio_msgs, rcm_events


def race_state_for_lap(lap_state: dict[str, Any], risk_tolerance: float, context: LapContext):
    """Adapt the already collected events to the shared race-state builder."""
    from src.agents.race_state_builder import build_race_state

    radio_msgs, rcm_events = context
    race_state = build_race_state(
        lap_state, risk_tolerance=risk_tolerance, radio_msgs=radio_msgs, rcm_events=rcm_events
    )
    # Pydantic validates the public list and drops its private replay metadata.
    race_state.rcm_events = rcm_events
    return race_state
