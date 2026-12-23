"""Eligibility for reusing a successful rich Arcade synthesis."""

from __future__ import annotations

import os
from collections.abc import Set
from copy import deepcopy
from dataclasses import dataclass, replace
from math import isfinite
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.agents.pace_agent import PaceOutput
    from src.agents.pit_strategy_agent import PitStrategyOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.strategy_orchestrator import RaceState, _LLMSynthesis
    from src.agents.tire_agent import TireOutput

DEFAULT_INTERVAL = 4
INTERVALS = (3, 4, 5)
# Match the existing stint-end guard's three-lap tolerance for prediction drift.
_STINT_END_TOLERANCE = 3


def arcade_interval() -> int | None:
    """Read the explicit Arcade opt-in and its interval."""
    if os.getenv("F1_STRAT_RICH_CADENCE") != "1":
        return None

    try:
        interval = int(os.getenv("F1_STRAT_RICH_INTERVAL", str(DEFAULT_INTERVAL)))
    except ValueError as exc:
        raise ValueError("F1_STRAT_RICH_INTERVAL must be 3, 4, or 5") from exc
    if interval not in INTERVALS:
        raise ValueError("F1_STRAT_RICH_INTERVAL must be 3, 4, or 5")
    return interval


@dataclass(frozen=True)
class RichLapSignals:
    """Race and specialist evidence checked before reusing a synthesis."""

    lap: int
    session: tuple[int | None, str | None, int | str | None, str]
    total_laps: int
    active: frozenset[str]
    best_mc: str
    warning_level: str
    neutralisation: tuple[bool, bool]
    has_alerts: bool
    position: int
    compound: str
    stint: int | None
    tyre_life: int
    rainfall: bool
    pit_plan: tuple[str, int | None, str, str | None] | None
    cliff_lap: float | None


@dataclass(frozen=True)
class RichCadence:
    """The latest completed lap and the raw successful N31 synthesis."""

    latest: RichLapSignals
    last_synthesis_lap: int
    cliff_lap_at_synthesis: float | None
    synthesis: _LLMSynthesis


def lap_signals(
    *,
    race_state: RaceState,
    lap_state: dict[str, Any],
    active: Set[str],
    best_mc: str,
    tire_out: TireOutput,
    situation_out: RaceSituationOutput,
    radio_out: RadioOutput,
    pit_out: PitStrategyOutput | None,
) -> RichLapSignals:
    """Snapshot the current lap after routing and Monte Carlo."""
    meta = lap_state.get("session_meta") or {}
    driver = lap_state.get("driver") or {}
    gp = meta.get("gp_name") or meta.get("gp") or lap_state.get("gp_name") or lap_state.get("gp")
    session_key = meta.get("session_key", lap_state.get("session_key"))
    neutralised = situation_out.sc_currently_active
    cliff_p50 = tire_out.laps_to_cliff_p50
    cliff_lap = (
        race_state.lap + cliff_p50 if cliff_p50 is not None and isfinite(cliff_p50) else None
    )
    pit_plan = None
    if pit_out is not None:
        pit_plan = (
            pit_out.action,
            pit_out.recommended_lap,
            pit_out.compound_recommendation,
            pit_out.undercut_target,
        )
    return RichLapSignals(
        lap=race_state.lap,
        session=(lap_state.get("year", meta.get("year")), gp, session_key, race_state.driver),
        total_laps=race_state.total_laps,
        active=frozenset(active),
        best_mc=best_mc,
        warning_level=tire_out.warning_level,
        neutralisation=(neutralised, neutralised and situation_out.vsc_active),
        has_alerts=bool(radio_out.alerts),
        position=race_state.position,
        compound=race_state.compound,
        stint=driver.get("stint"),
        tyre_life=race_state.tyre_life,
        rainfall=race_state.rainfall,
        pit_plan=pit_plan,
        cliff_lap=cliff_lap,
    )


def _event_changed(current: RichLapSignals, last: RichLapSignals) -> bool:
    return (
        current.active != last.active
        or current.best_mc != last.best_mc
        or current.warning_level != last.warning_level
        or current.neutralisation != last.neutralisation
        or current.position != last.position
        or current.compound != last.compound
        or current.stint != last.stint
        or current.tyre_life not in (last.tyre_life, last.tyre_life + 1)
        or current.rainfall != last.rainfall
        or current.pit_plan != last.pit_plan
    )


def _plan_is_current(
    previous: RichCadence,
    current: RichLapSignals,
    pace_out: PaceOutput | None,
) -> bool:
    synth = previous.synthesis
    if synth.action != "STAY_OUT" or synth.action != current.best_mc:
        return False

    if current.pit_plan is not None:
        action, recommended_lap, _, _ = current.pit_plan
        if action in ("PIT_NOW", "UNDERCUT", "REACTIVE_SC"):
            return False
        if recommended_lap is not None and recommended_lap <= current.lap:
            return False

    targets = (synth.pit_lap_target, synth.expected_stint_end)
    old_cliff, new_cliff = previous.cliff_lap_at_synthesis, current.cliff_lap
    for target in targets:
        if target is None:
            continue
        if not current.lap < target <= current.total_laps or old_cliff is None or new_cliff is None:
            return False
        if target > min(old_cliff, new_cliff) or abs(new_cliff - old_cliff) > _STINT_END_TOLERANCE:
            return False

    target_time = synth.target_lap_time_s
    return (
        target_time is None
        or current.neutralisation[0]  # The assembler blanks the green-flag target under SC/VSC.
        or (pace_out is not None and 0 < pace_out.ci_p10 <= target_time <= pace_out.ci_p90)
    )


def reusable_synthesis(
    previous: RichCadence | None,
    current: RichLapSignals,
    interval: int,
    pace_out: PaceOutput | None,
) -> RichCadence | None:
    """Return the prior synthesis only while the same hold is still valid."""
    if previous is None or current.has_alerts:
        return None
    last = previous.latest
    if (
        current.session != last.session
        or current.total_laps != last.total_laps
        or current.lap != last.lap + 1
        or current.lap - previous.last_synthesis_lap >= interval
        or _event_changed(current, last)
        or not _plan_is_current(previous, current, pace_out)
    ):
        return None
    return previous


def completed_lap(
    current: RichLapSignals,
    synth: _LLMSynthesis,
    reused: RichCadence | None,
) -> RichCadence:
    """Advance continuity only after the current lap has been assembled."""
    if reused is not None:
        return replace(reused, latest=current)
    return RichCadence(
        latest=current,
        last_synthesis_lap=current.lap,
        cliff_lap_at_synthesis=current.cliff_lap,
        synthesis=deepcopy(synth),
    )
