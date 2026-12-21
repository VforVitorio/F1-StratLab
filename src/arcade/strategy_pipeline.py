"""Arcade-local strategy pipeline: thin delegate over the shared engine.

The arcade process runs the full N31 multi-agent pipeline in-process (no backend
SSE hop) so its dashboard subprocess can subscribe to the arcade TCP stream and
receive both the synthesised ``StrategyRecommendation`` and the raw per-sub-agent
outputs on the same wire.

This module was a body-copy of
``src.agents.strategy_orchestrator.run_strategy_orchestrator_from_state`` with a
"mirror the change here" warning: the exact drift the audit (AUDIT_P2B_CORE_COMPUTE
F10) flagged and the #166 crash proved real. It now delegates to the single shared
engine ``src.strategy.inference.engine.run_lap`` (``rich`` profile), which reproduces
the orchestrator byte-for-byte AND returns the agent outputs. One code path, three
surfaces; nothing to keep in sync by hand.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Literal

import pandas as pd

from src.f1_strat_manager.provider import resolve_provider
from src.strategy.inference.engine import run_lap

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
        selected = resolve_provider(provider)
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

    ``no_llm`` (#1155) selects ``run_lap``'s deterministic profile instead of
    the LLM-synthesised one: ``True`` routes through ``"no-llm"`` (zero LLM
    clients, ``src/strategy/inference/no_llm.py``), ``False`` keeps the
    existing ``"rich"`` profile. The caller carried this flag through two
    dataclasses and a constructor call without it ever reaching here, so
    setting it on the arcade's request changed nothing and the arcade always
    ran the paid path.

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
    profile: Literal["rich", "no-llm"] = "no-llm" if no_llm else "rich"
    with _lap_provider(provider, no_llm=no_llm):
        rec, agent_outputs, timings = run_lap(
            race_state, laps_df, lap_state, profile=profile, memory=memory
        )
    if logger.isEnabledFor(logging.DEBUG):
        breakdown = " ".join(f"{stage}={seconds:.3f}s" for stage, seconds in timings.items())
        logger.debug("lap %s pipeline stages: %s", getattr(race_state, "lap", "?"), breakdown)
    return rec, agent_outputs
