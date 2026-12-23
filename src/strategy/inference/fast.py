"""Event and interval triggers for the fast profile's final synthesis."""

from __future__ import annotations

import os
from collections.abc import Set
from typing import TYPE_CHECKING, Any

from src.strategy.inference.decision_memory import FastCadence, FastLapSignals

if TYPE_CHECKING:
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.strategy_orchestrator import RaceState
    from src.agents.tire_agent import TireOutput
    from src.strategy.inference.decision_memory import DecisionMemory


def _synthesis_interval() -> int:
    try:
        interval = int(os.getenv("F1_STRAT_FAST_INTERVAL", "4"))
    except ValueError as exc:
        raise ValueError("F1_STRAT_FAST_INTERVAL must be a positive integer") from exc
    if interval < 1:
        raise ValueError("F1_STRAT_FAST_INTERVAL must be a positive integer")
    return interval


def _reasserts_neutralisation(alert: dict[str, Any], situation: RaceSituationOutput) -> bool:
    # The tracker repeats the standard deployment message with the current lap.
    # The neutralisation transition already triggers N31 on deployment or restart.
    if alert.get("source") != "rcm" or not situation.sc_currently_active:
        return False
    deployment = "VIRTUAL_SAFETY_CAR_DEPLOYED" if situation.vsc_active else "SAFETY_CAR_DEPLOYED"
    return alert.get("event_type") == deployment and alert.get("message") == deployment.replace(
        "_", " "
    )


def _lap_signals(
    *,
    race_state: RaceState,
    lap_state: dict[str, Any],
    active: Set[str],
    best_mc: str,
    tire_out: TireOutput,
    situation_out: RaceSituationOutput,
    radio_out: RadioOutput,
) -> FastLapSignals:
    meta = lap_state.get("session_meta")
    if not isinstance(meta, dict):
        meta = {}
    year = lap_state.get("year")
    if year is None:
        year = meta.get("year")
    gp = meta.get("gp_name") or meta.get("gp") or lap_state.get("gp_name") or lap_state.get("gp")
    session_key = meta.get("session_key", lap_state.get("session_key"))
    neutralised = situation_out.sc_currently_active

    # The window can contain the same alert on several consecutive laps.
    # Compare identities without depending on list order or NLP annotations.
    alerts = frozenset(
        tuple(
            alert.get(key)
            for key in ("source", "driver", "intent", "event_type", "message", "lap", "timestamp")
        )
        for alert in radio_out.alerts
        if not _reasserts_neutralisation(alert, situation_out)
    )
    return FastLapSignals(
        lap=race_state.lap,
        session=(year, gp, session_key, race_state.driver),
        active=frozenset(active),
        best_mc=best_mc,
        warning_level=tire_out.warning_level,
        neutralisation=(neutralised, neutralised and situation_out.vsc_active),
        alerts=alerts,
    )


def _previous_lap(memory: DecisionMemory, current: FastLapSignals) -> FastCadence | None:
    previous = memory.fast_cadence
    if previous is None or current.session != previous.latest.session:
        return None
    if current.lap != previous.latest.lap + 1:
        return None
    return previous


def should_synthesize(
    memory: DecisionMemory | None,
    *,
    race_state: RaceState,
    lap_state: dict[str, Any],
    active: Set[str],
    best_mc: str,
    tire_out: TireOutput,
    situation_out: RaceSituationOutput,
    radio_out: RadioOutput,
) -> bool:
    """Check the current lap against committed cadence without modifying memory."""
    interval = _synthesis_interval()
    if memory is None:
        return True

    current = _lap_signals(
        race_state=race_state,
        lap_state=lap_state,
        active=active,
        best_mc=best_mc,
        tire_out=tire_out,
        situation_out=situation_out,
        radio_out=radio_out,
    )
    previous = _previous_lap(memory, current)
    if previous is None or previous.last_synthesis_lap is None:
        return True
    # A stop without N28 evidence needs a fresh compound and target plan.
    if "N28" not in active and best_mc in {"PIT_NOW", "UNDERCUT", "OVERCUT"}:
        return True
    if current.lap - previous.last_synthesis_lap >= interval:
        return True

    last = previous.latest
    return (
        current.active != last.active
        or current.best_mc != last.best_mc
        or current.warning_level != last.warning_level
        or current.neutralisation != last.neutralisation
        or bool(current.alerts - last.alerts)
    )


def record_synthesis(
    memory: DecisionMemory | None,
    *,
    race_state: RaceState,
    lap_state: dict[str, Any],
    active: Set[str],
    best_mc: str,
    tire_out: TireOutput,
    situation_out: RaceSituationOutput,
    radio_out: RadioOutput,
    synthesized: bool = True,
) -> None:
    """Commit a completed fast lap after assembly, including quiet laps."""
    if memory is None:
        return

    current = _lap_signals(
        race_state=race_state,
        lap_state=lap_state,
        active=active,
        best_mc=best_mc,
        tire_out=tire_out,
        situation_out=situation_out,
        radio_out=radio_out,
    )
    if synthesized:
        last_synthesis_lap = current.lap
    else:
        previous = _previous_lap(memory, current)
        last_synthesis_lap = previous.last_synthesis_lap if previous is not None else None
    memory.fast_cadence = FastCadence(latest=current, last_synthesis_lap=last_synthesis_lap)


def reset_cadence(memory: DecisionMemory | None) -> None:
    """Clear fast cadence on a profile switch."""
    if memory is not None:
        memory.fast_cadence = None
