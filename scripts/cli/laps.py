"""Process one strategy replay and expose outcomes for display and summary."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from src.agents.race_state_builder import build_race_state
from src.strategy.inference.decision_memory import DecisionMemory

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from scripts.cli.race_data import RaceData
    from scripts.cli.radio import RadioSession
    from src.agents.strategy_orchestrator import StrategyRecommendation
    from src.strategy.inference.engine import Profile


@dataclass(frozen=True)
class LapTelemetry:
    """Keep the displayed driver data and optional rival beside the outcome."""

    compound: str
    tyre_life: int
    position: int
    lap_time_s: float
    gap_ahead_s: float
    rival: dict[str, Any] | None


@dataclass(frozen=True)
class LapOutcome:
    """Carry one history row's inputs and any detail or diagnostic it produces.

    Only OK outcomes carry a recommendation and agent outputs. DNF and
    INCOMPLETE outcomes have no telemetry or elapsed time. ERROR carries
    telemetry, elapsed time and the original exception for verbose display.
    """

    lap_num: int
    status: Literal["OK", "DNF", "INCOMPLETE", "ERROR"]
    telemetry: LapTelemetry | None = None
    recommendation: StrategyRecommendation | None = None
    agent_outputs: dict[str, Any] | None = None
    prior_history: str | None = None
    call_changed: bool = False
    elapsed_s: float | None = None
    error: Exception | None = None
    input_fingerprint: str | None = None


def _canonical_fingerprint_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        # Encode key types before sorting so 1 and "1" remain separate.
        entries = [
            (
                type(key).__qualname__,
                json.dumps(_canonical_fingerprint_value(key), separators=(",", ":"), default=str),
                _canonical_fingerprint_value(item),
            )
            for key, item in value.items()
        ]
        entries.sort(key=lambda entry: (entry[0], entry[1]))
        return {"mapping": entries}
    if isinstance(value, (list, tuple)):
        return [_canonical_fingerprint_value(item) for item in value]
    return value


def _lap_input_fingerprint(state: Any, lap_state: dict[str, Any], history: str | None) -> str:
    """Fingerprint the actual session, radio, race-control and memory inputs."""
    model_dump = getattr(state, "model_dump", None)
    if callable(model_dump):
        state_snapshot = model_dump(mode="python")
    else:
        snapshot = object.__getstate__(state)
        state_snapshot = state if snapshot is None or isinstance(state, Mapping) else snapshot
    payload = json.dumps(
        _canonical_fingerprint_value([lap_state, state_snapshot, history]),
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _lap_telemetry(
    driver: dict[str, Any],
    rivals: list[dict[str, Any]],
    rival_code: str | None,
) -> LapTelemetry:
    position = int(driver["position"] or 0)
    tyre_life = int(driver["tyre_life"] or 0)
    try:
        lap_time_s = float(driver["lap_time_s"] or 0.0)
    except (TypeError, ValueError):
        lap_time_s = 0.0

    car_ahead = next((car for car in rivals if car.get("position") == position - 1), None)
    interval = car_ahead.get("interval_to_driver_s") if car_ahead else None
    # This measured gap also drives synthetic radio. RaceState builds its own gap.
    try:
        gap_ahead_s = abs(float(interval)) if interval is not None else 0.0
    except (TypeError, ValueError):
        gap_ahead_s = 0.0

    rival = None
    if rival_code:
        rival = next((car for car in rivals if car.get("driver", "").upper() == rival_code), None)
    telemetry = LapTelemetry(
        driver.get("compound", "?"), tyre_life, position, lap_time_s, gap_ahead_s, rival
    )
    return telemetry


def _process_lap(
    lap_state: dict[str, Any],
    race: RaceData,
    radio: RadioSession,
    memory: DecisionMemory,
    *,
    driver: str,
    profile: Profile,
    rival_code: str | None,
    on_start: Callable[[int], None] | None,
    on_inference_start: Callable[[int], None] | None,
) -> LapOutcome:
    lap_num = lap_state["lap_number"]
    driver_state = lap_state.get("driver", {})
    if not driver_state:
        return LapOutcome(lap_num, "DNF")
    if any(driver_state.get(key) is None for key in ("position", "tyre_life", "lap_time_s")):
        return LapOutcome(lap_num, "INCOMPLETE")

    # Keep engine initialization failures outside the recoverable lap errors.
    from src.strategy.inference.engine import run_lap

    telemetry = _lap_telemetry(driver_state, lap_state.get("rivals", []), rival_code)
    started_at = time.monotonic()
    prior_history = None
    input_fingerprint = None
    if on_start is not None:
        on_start(lap_num)

    try:
        state = build_race_state(lap_state, driver=driver)
        radio.apply_to_lap(
            state,
            lap_num=lap_num,
            compound=telemetry.compound,
            tyre_life=telemetry.tyre_life,
            position=telemetry.position,
            gap_ahead=telemetry.gap_ahead_s,
        )
        prior_history = memory.block()
        input_fingerprint = _lap_input_fingerprint(state, lap_state, prior_history)
        if on_inference_start is not None:
            on_inference_start(lap_num)
        recommendation, outputs, _ = run_lap(
            state, race.laps_df, lap_state, profile=profile, memory=memory
        )
        memory.record(lap_num, recommendation)
        call_changed = memory.last_call_changed()
    except Exception as exc:
        return LapOutcome(
            lap_num,
            "ERROR",
            telemetry,
            prior_history=prior_history,
            elapsed_s=time.monotonic() - started_at,
            error=exc,
            input_fingerprint=input_fingerprint,
        )

    return LapOutcome(
        lap_num,
        "OK",
        telemetry,
        recommendation,
        outputs,
        prior_history,
        call_changed,
        time.monotonic() - started_at,
        input_fingerprint=input_fingerprint,
    )


def iter_lap_outcomes(
    race: RaceData,
    radio: RadioSession,
    *,
    driver: str,
    profile: Profile,
    rival: str | None = None,
    on_start: Callable[[int], None] | None = None,
    on_inference_start: Callable[[int], None] | None = None,
) -> Iterator[LapOutcome]:
    """Yield every in-range row with fresh memory for this invocation.

    The optional callback runs once before each eligible lap's agent work so
    the caller can update progress while inference is running.
    """
    memory = DecisionMemory()
    rival_code = rival.upper() if rival else None
    for lap_state in race.replay.replay():
        lap_num = lap_state["lap_number"]
        if lap_num < race.lap_start:
            continue
        if lap_num > race.lap_end:
            break
        yield _process_lap(
            lap_state,
            race,
            radio,
            memory,
            driver=driver,
            profile=profile,
            rival_code=rival_code,
            on_start=on_start,
            on_inference_start=on_inference_start,
        )
