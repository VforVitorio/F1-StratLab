"""Arcade-local strategy pipeline: thin delegate over the shared engine.

The arcade process runs the full N31 multi-agent pipeline in-process (no backend
SSE hop) so its dashboard subprocess can subscribe to the arcade TCP stream and
receive both the synthesised ``StrategyRecommendation`` and the raw per-sub-agent
outputs on the same wire.

The shared engine computes specialist outputs and the final recommendation
in one pass. Online replays default to rich and can select fast synthesis.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

import pandas as pd

from src.f1_strat_manager.profiles import replay_profile
from src.f1_strat_manager.provider import resolve_launch_provider
from src.strategy.inference.engine import run_lap
from src.strategy.inference.rich_cadence import arcade_interval

logger = logging.getLogger(__name__)
_provider_lock = threading.Lock()

if TYPE_CHECKING:  # pragma: no cover, only for type hints
    from src.agents.strategy_orchestrator import RaceState, StrategyRecommendation
    from src.strategy.inference.decision_memory import DecisionMemory


@contextmanager
def _lap_provider(provider: str | None, *, no_llm: bool) -> Iterator[None]:
    """Expose the selected provider to the shared engine's agent factories."""
    if no_llm:
        yield
        return

    # The rich engine runs some agents on its own threads. They read the
    # process environment, so keep it stable for the whole call.
    key = "F1_LLM_PROVIDER"
    with _provider_lock:
        selected = resolve_launch_provider(provider)
        assert selected is not None
        previous = os.environ.get(key)
        os.environ[key] = selected
        try:
            yield
        finally:
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous


def run_strategy_pipeline(
    race_state: "RaceState",
    laps_df: pd.DataFrame,
    lap_state: dict | None = None,
    memory: "DecisionMemory | None" = None,
    no_llm: bool = False,
    *,
    provider: str | None = None,
) -> tuple["StrategyRecommendation", dict]:
    """Run the full N31 pipeline; return the recommendation and per-agent outputs.

    Rich synthesis requires a provider argument or ``F1_LLM_PROVIDER``.
    ``no_llm`` selects deterministic inference independently of that setting.
    The ``agent_outputs`` dict
    carries the same keys as before (``pace_out``/``tire_out``/
    ``situation_out``/``radio_out``/``pit_out``/``regulation_context``/
    ``rag``/``active``) plus ``guardrail_reason``.

    Offline replay bypasses provider selection even if fast mode is configured.

    **The stage timings are LOGGED, not returned and not broadcast (#1045).**
    This docstring used to say they were dropped here and that "a future arcade
    change may forward it on the TCP stream", which stayed a promise rather than
    a plan while the measurement was paid for on every lap and thrown away on the
    same line. All three callers of ``run_lap`` discarded it, so nothing has ever
    consumed it.

    They go to the log rather than to the wire because they are DIAGNOSTIC: a pit
    wall does not show model latency, this window has no diagnostics tier, and
    putting six numbers on a surface built for a decision is how a panel becomes a
    drawer. In a log they cost nothing per tick and they are there when a lap is
    slow, which is the only moment anyone wants them.

    DEBUG and not INFO: this runs once per lap of every arcade race.
    """
    profile = replay_profile(no_llm=no_llm)
    interval = arcade_interval() if profile == "rich" and memory is not None else None
    rich_options = {"rich_interval": interval} if interval is not None else {}
    with _lap_provider(provider, no_llm=no_llm):
        rec, agent_outputs, timings = run_lap(
            race_state, laps_df, lap_state, profile=profile, memory=memory, **rich_options
        )
    if logger.isEnabledFor(logging.DEBUG):
        breakdown = " ".join(f"{stage}={seconds:.3f}s" for stage, seconds in timings.items())
        logger.debug("lap %s pipeline stages: %s", getattr(race_state, "lap", "?"), breakdown)
    return rec, agent_outputs
