"""Schedule the four always-on strategy agents for rich and fast inference."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import copy_context
from functools import partial
from threading import Lock
from typing import TYPE_CHECKING, Literal, TypeVar

if TYPE_CHECKING:
    import pandas as pd

    from src.agents.pace_agent import PaceOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.strategy_orchestrator import RaceState
    from src.agents.tire_agent import TireOutput

_Result = TypeVar("_Result")
_Profile = Literal["rich", "fast"]
_Outputs = tuple["PaceOutput", "TireOutput", "RaceSituationOutput", "RadioOutput"]

# These locks cover concurrent laps entering this scheduler.
_stage_locks = {
    "pace": Lock(),
    "tire": Lock(),
    "situation": Lock(),
    "radio": Lock(),
}
_provider_lock = Lock()


def provider_session():
    """Serialize full laps and warmup probes unless provider overlap is enabled."""
    return nullcontext() if _allows_parallel("rich") else _provider_lock


class AlwaysOnStageError(RuntimeError):
    """An always-on agent failed. The original error is kept as its cause."""

    def __init__(self, stage: str, cause: Exception) -> None:
        self.stage = stage
        super().__init__(f"Always-on {stage} stage failed: {cause}")


def _allows_parallel(profile: _Profile) -> bool:
    if os.getenv("F1_STRAT_PARALLEL_AGENTS") != "1":
        return False
    if profile == "fast":
        return True
    if os.getenv("F1_LLM_PROVIDER") == "chatgpt":
        return True
    # The flag opts in to overlapping standard OpenAI requests. A local
    # server or custom endpoint has an unknown concurrency budget.
    return (
        os.getenv("F1_LLM_PROVIDER") == "openai"
        and not os.getenv("OPENAI_BASE_URL")
        and not os.getenv("OPENAI_API_BASE")
    )


def _run_stage(
    stage: str, operation: Callable[[], _Result], *, cold_radio: bool = False
) -> _Result:
    try:
        with _stage_locks[stage]:
            if cold_radio:
                # Model construction draws from the same Torch generator as
                # tire inference, including calls outside this scheduler.
                from src.agents._shared_defaults import _TORCH_LOCK

                with _TORCH_LOCK:
                    return operation()
            return operation()
    except Exception as exc:
        raise AlwaysOnStageError(stage, exc) from exc


def _submit(pool: ThreadPoolExecutor, stage: Callable[[], _Result]) -> Future[_Result]:
    # Each worker needs its own context for request-local state and callbacks.
    return pool.submit(copy_context().run, stage)


def _schedule(
    pace: Callable[[], PaceOutput],
    tire: Callable[[], TireOutput],
    situation: Callable[[], RaceSituationOutput],
    radio: Callable[[], RadioOutput],
    *,
    four_way: bool,
) -> _Outputs:
    if four_way:
        with ThreadPoolExecutor(max_workers=4) as pool:
            pace_future = _submit(pool, pace)
            situation_future = _submit(pool, situation)
            tire_future = _submit(pool, tire)
            radio_future = _submit(pool, radio)
            # Observe failures in the same order as in pairwise mode.
            pace_out = pace_future.result()
            situation_out = situation_future.result()
            tire_out = tire_future.result()
            radio_out = radio_future.result()
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            pace_future = _submit(pool, pace)
            situation_future = _submit(pool, situation)
            pace_out = pace_future.result()
            situation_out = situation_future.result()
        tire_out = tire()
        radio_out = radio()

    return pace_out, tire_out, situation_out, radio_out


def run_always_on(
    race_state: RaceState, laps_df: pd.DataFrame, lap_state: dict, *, profile: _Profile
) -> _Outputs:
    """Return pace, tire, situation and radio outputs for the same lap.

    Pace and situation overlap by default. Four-way work requires explicit
    opt-in, a compatible provider when synthesizing, and a radio stage that
    can run without initializing NLP models alongside tire inference.
    """
    if profile not in ("rich", "fast"):
        raise ValueError(f"Unsupported always-on profile: {profile!r}")

    from src.agents.pace_agent import run_pace_agent_from_state
    from src.agents.radio_agent import CFG as radio_config
    from src.agents.radio_agent import _to_radio_message, _to_rcm_event
    from src.strategy.inference.direct_conditional import run_radio
    from src.strategy.inference.direct_models import run_situation, run_tire

    radio_msgs = [_to_radio_message(item) for item in race_state.radio_msgs]
    rcm_events = [_to_rcm_event(item) for item in race_state.rcm_events]
    sit_lap_state = {**lap_state, "rcm_events": rcm_events}
    radio_lap_state = {
        **lap_state,
        "lap": race_state.lap,
        "radio_msgs": radio_msgs,
        "rcm_events": rcm_events,
    }

    cold_radio = bool(radio_msgs) and radio_config._pipeline is None
    pace = partial(_run_stage, "pace", partial(run_pace_agent_from_state, lap_state))
    tire = partial(_run_stage, "tire", partial(run_tire, lap_state, laps_df, profile=profile))
    situation = partial(
        _run_stage, "situation", partial(run_situation, sit_lap_state, laps_df, profile=profile)
    )
    radio = partial(
        _run_stage,
        "radio",
        partial(run_radio, radio_lap_state, laps_df, profile=profile),
        cold_radio=cold_radio,
    )

    four_way = _allows_parallel(profile) and not cold_radio
    return _schedule(pace, tire, situation, radio, four_way=four_way)
