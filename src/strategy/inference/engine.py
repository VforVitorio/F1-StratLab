"""Shared inference for CLI, Arcade and backend simulations.

Rich and fast compute fresh specialist data and Monte Carlo scores on every
lap. Rich synthesizes every lap by default. Arcade can opt in to reusing
a valid rich synthesis. Fast has its own cadence and deterministic quiet laps.
The caller owns recommendation history. Offline inference never constructs a provider.

Anti-drift guards in tests/engine/test_engine_threads_every_argument.py check
the prompt and recommendation arguments against the standalone orchestrator.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any, Literal

import pandas as pd

if TYPE_CHECKING:
    # Type-only: importing it for real would put a strategy-layer import in the
    # engine's import graph for a value the engine never constructs.
    from src.strategy.inference.decision_memory import DecisionMemory

from src.agents.strategy_orchestrator import (
    CFG,
    RaceState,
    StrategyRecommendation,
    _assemble_recommendation,
    _build_orchestrator_prompt,
    _format_regulation_sources,
    _decide_agents_to_call,
    _get_orchestrator_llm,
    _live_drivers_from,
    _run_mc_simulation,
    best_mc_candidate,
    race_context_from_lap_state,
)
from src.agents.position_projection import project_rejoin
from src.f1_strat_manager.gp_slugs import resolve_gp_key
from src.f1_strat_manager.laps_augment import decision_laps_at, decision_weather_at

from src.strategy.inference import fast, rich_cadence
from src.strategy.inference.parallel import provider_session, run_always_on
from src.f1_strat_manager.profiles import PROFILES, Profile
from src.nlp.rcm_state import take_rcm_history

logger = logging.getLogger(__name__)


# Re-exported from the leaf module `scoping`, where it now lives: importing THIS module
# instantiates the radio agent's three transformer models, and the backend needs the
# scoping rule without paying for them. Kept importable under the old name because
# callers and tests already reference `engine._scope_laps_to_gp`.
from src.strategy.inference.scoping import _scope_laps_to_gp, season_of  # noqa: E402


class _StageTimer:
    """``perf_counter`` context manager that records one stage's wall time.

    Kept tiny and side-effect-local: it only writes its own key into the shared
    ``timings`` dict on exit, so a stage's cost is captured even if it raises.
    """

    def __init__(self, timings: dict[str, float], key: str) -> None:
        self._timings = timings
        self._key = key

    def __enter__(self) -> "_StageTimer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self._timings[self._key] = time.perf_counter() - self._start


def run_lap(
    race_state: RaceState,
    laps_df: pd.DataFrame,
    lap_state: dict[str, Any] | None = None,
    *,
    profile: Profile = "rich",
    return_agent_outputs: bool = True,
    memory: "DecisionMemory | None" = None,
    rich_interval: int | None = None,
) -> tuple[StrategyRecommendation, dict[str, Any] | None, dict[str, float]]:
    """Run one lap of the N31 strategy pipeline and return everything a surface needs.

    Args:
        race_state: The orchestrator's Pydantic ``RaceState`` (unchanged).
        laps_df: Full laps frame (featured parquet slice or an RSM-fed frame).
        lap_state: RSM-shaped per-lap dict. ``None`` builds the minimal default
            (``_build_default_lap_state``), matching the orchestrator's own inline
            fallback so callers that only have a ``race_state`` still work.
        profile: Rich, event-driven fast, or provider-free no-llm.
        return_agent_outputs: Include the intermediate outputs in the result.
        memory: Per-race history supplied by the caller. Fast also tracks
            successful lap signals here. Without memory each lap is independent.
        rich_interval: Rich Arcade opt-in interval in laps. Requires per-replay memory.

    Returns:
        ``(recommendation, agent_outputs | None, stage_timings)`` where
        ``recommendation`` is always a real ``StrategyRecommendation`` (never an
        ad-hoc dict), ``agent_outputs`` carries the six sub-agent dataclasses +
        routing/RAG context (see ``_assemble_agent_outputs``), and
        ``stage_timings`` maps each stage name to its seconds.

    Raises:
        ValueError: on an unknown profile.
    """
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; expected one of {PROFILES}")

    # The RCM handoff identifies the caller's original frame. GP scoping and the
    # decision cutoff run next so every profile sees only available race observations.
    session_meta = lap_state.get("session_meta") if lap_state is not None else None
    pending_rcm_history = take_rcm_history(laps_df, race_state.lap, session_meta)
    race_laps = _scope_laps_to_gp(laps_df, lap_state, race_state)
    year = session_meta.get("year") if isinstance(session_meta, dict) else None
    laps_df = decision_laps_at(race_laps, race_state.lap, year=year)
    laps_df = decision_weather_at(laps_df, race_state.driver, race_state.lap, year=year)
    rcm_history = getattr(race_state.rcm_events, "history", ()) or pending_rcm_history
    if lap_state is None and (rcm_history or laps_df.empty):
        lap_state = _build_default_lap_state(race_state, laps_df, race_laps=race_laps)
    if rcm_history:
        lap_state = {**lap_state, "rcm_history": rcm_history}

    if profile != "fast" and memory is not None:
        fast.reset_cadence(memory)
    if profile != "rich" or memory is None:
        rich_interval = None
    if rich_interval is None and memory is not None:
        memory.rich_cadence = None
    elif rich_interval is not None and rich_interval not in rich_cadence.INTERVALS:
        raise ValueError("rich_interval must be 3, 4, or 5")
    if profile in ("rich", "fast"):
        if laps_df.empty and lap_state is not None:
            lap_state = _rich_lap_state_with_year(lap_state, race_laps)
        memory_block = memory.block() if memory is not None else ""
        with provider_session():
            return _run_rich(
                race_state,
                laps_df,
                lap_state,
                return_agent_outputs,
                memory_block,
                profile=profile,
                memory=memory,
                rich_interval=rich_interval,
            )
    # Imported lazily so the provider-backed paths never pay the no_llm imports.
    from src.strategy.inference.no_llm import run_no_llm_lap

    return run_no_llm_lap(race_state, laps_df, lap_state, return_agent_outputs)


def _rich_lap_state_with_year(
    lap_state: dict[str, Any],
    laps_df: pd.DataFrame,
) -> dict[str, Any]:
    """Expose the season at the top level for the rich conditional-agent adapter.

    RaceStateManager's public schema keeps it under ``session_meta``. The rich
    path's RAG call still consumes ``lap_state["year"]``, so adapt a copy at
    this boundary instead of changing the shared lap-state contract.
    """
    if lap_state.get("year") is not None:
        return lap_state

    session_meta = lap_state.get("session_meta") or {}
    year = session_meta.get("year") if isinstance(session_meta, dict) else None
    if year is None:
        year = season_of(laps_df)

    lap_state_with_year = {**lap_state, "year": int(year)}
    return lap_state_with_year


def _run_rich(
    race_state: RaceState,
    laps_df: pd.DataFrame,
    lap_state: dict[str, Any] | None,
    return_agent_outputs: bool,
    memory_block: str | None = "",
    *,
    profile: Literal["rich", "fast"] = "rich",
    memory: "DecisionMemory | None" = None,
    rich_interval: int | None = None,
) -> tuple[StrategyRecommendation, dict[str, Any] | None, dict[str, float]]:
    """Run provider-backed inference, preserving the original assembly guards."""
    from src.strategy.inference.direct_conditional import run_conditional

    timings: dict[str, float] = {}
    if lap_state is None:
        lap_state = _build_default_lap_state(race_state, laps_df)
    lap_state = _rich_lap_state_with_year(lap_state, laps_df)

    with _StageTimer(timings, "always_on"):
        pace_out, tire_out, situation_out, radio_out = run_always_on(
            race_state, laps_df, lap_state, profile=profile
        )

    with _StageTimer(timings, "routing"):
        active = _decide_agents_to_call(
            tire_warning=tire_out.warning_level,
            sc_prob_3lap=situation_out.sc_prob_3lap,
            radio_alerts=radio_out.alerts,
            sc_currently_active=situation_out.sc_currently_active,
        )

    with _StageTimer(timings, "conditional"):
        pit_out, regulation_context, rag_dict = run_conditional(
            sc_prob_threshold=CFG.sc_prob_threshold,
            profile=profile,
            active=active,
            lap_state=lap_state,
            tire_out=tire_out,
            situation_out=situation_out,
            race_state=race_state,
            laps_df=laps_df,
        )
        regulation_context = regulation_context or ""

    with _StageTimer(timings, "mc"):
        _ctx = race_context_from_lap_state(lap_state, race_state)
        # The draws the candidates are scored on, borrowed rather than re-drawn.
        # The rejoin readout answers a different question about the same stop,
        # and two samplings would put two answers for one lap on one screen.
        # Empty when the legacy path ran, which is the readout's idle signal.
        mc_draws: dict[str, Any] = {}
        mc_results = _run_mc_simulation(
            pace_out=pace_out,
            tire_out=tire_out,
            situation_out=situation_out,
            pit_out=pit_out,
            alpha=race_state.risk_tolerance,
            rivals=(lap_state or {}).get("rivals"),
            position=_ctx.get("position"),
            laps_remaining=_ctx.get("laps_remaining"),
            pit_context=_ctx.get("pit_context"),
            capture=mc_draws,
        )
        best_mc = best_mc_candidate(mc_results)
        rejoin = _rejoin_from(mc_draws)

    with _StageTimer(timings, "synthesis"):
        guardrail_reason = None
        signals = dict(
            race_state=race_state,
            lap_state=lap_state,
            active=active,
            best_mc=best_mc,
            tire_out=tire_out,
            situation_out=situation_out,
            radio_out=radio_out,
        )
        rich_signals = None
        reused = None
        if rich_interval is not None and memory is not None:
            rich_signals = rich_cadence.lap_signals(**signals, pit_out=pit_out)
            reused = rich_cadence.reusable_synthesis(
                memory.rich_cadence, rich_signals, rich_interval, pace_out
            )
        synthesize = (
            reused is None if profile == "rich" else fast.should_synthesize(memory, **signals)
        )
        if synthesize:
            prompt = _build_orchestrator_prompt(
                race_state=race_state,
                mc_results=mc_results,
                best_mc=best_mc,
                pace_out=pace_out,
                tire_out=tire_out,
                situation_out=situation_out,
                pit_out=pit_out,
                radio_out=radio_out,
                regulation_context=regulation_context,
                regulation_sources=_format_regulation_sources(rag_dict),
                # The one argument in this call the orchestrator deliberately does NOT
                # pass: /recommend and the MCP tool are stateless per request and have no
                # race to accumulate over. tests/engine/test_memory_scope_is_deliberate.py
                # holds that asymmetry open, because the threading guard next to it only
                # looks the other way and is green on this by construction.
                memory_block=memory_block,
            )
            synth = _get_orchestrator_llm().invoke(prompt)
        elif reused is not None:
            # A prose trigger such as "next lap" has no machine-readable expiry.
            # Keep it on its original lap, never republish it as a new instruction.
            synth = reused.synthesis.model_copy(deep=True, update={"contingencies": []})
        else:
            from src.strategy.inference.guard_rails import apply_guard_rails
            from src.strategy.inference.no_llm import _deterministic_synthesis

            action, guardrail_reason = apply_guard_rails(
                best_mc,
                race_state.lap,
                race_state.total_laps,
                race_state.compound,
                race_state.tyre_life,
                tire_out.laps_to_cliff_p10,
                sc_active=situation_out.sc_currently_active,
            )
            synth = _deterministic_synthesis(action, guardrail_reason, profile="fast")
        rec = _assemble_recommendation(
            synth,
            pit_out,
            mc_results,
            regulation_context,
            sc_currently_active=situation_out.sc_currently_active,
            # Without this the LLM's free-text `undercut_target` ships unvalidated:
            # `_assemble_recommendation` reads a missing `live_drivers` as "unknown" and
            # lets it through by design. The orchestrator threads it; this path did not,
            # so #462's guard was dead on the `rich` profile — which is the DEFAULT for
            # /simulate, the arcade and the CLI. That is the whole class this engine
            # exists to prevent: one call sequence, or every caller drifts.
            live_drivers=_live_drivers_from(lap_state),
            # Same class, same profile, two arguments further along. Without
            # these `_clamp_expected_stint_end` has no physical anchor and
            # returns the LLM's `expected_stint_end` unclamped, so #433's guard
            # was dead everywhere the default profile runs. The fix for
            # `live_drivers` above landed and these two were missed, which is
            # the argument for the threading test rather than for reading the
            # call twice.
            cliff_p50=tire_out.laps_to_cliff_p50,
            total_laps=race_state.total_laps,
            current_lap=race_state.lap,
        )

    timings["total"] = sum(timings.values())

    agent_outputs = None
    if return_agent_outputs:
        agent_outputs = _assemble_agent_outputs(
            rejoin=rejoin,
            pace_out=pace_out,
            tire_out=tire_out,
            situation_out=situation_out,
            radio_out=radio_out,
            pit_out=pit_out,
            regulation_context=regulation_context,
            rag_dict=rag_dict,
            active=active,
            guardrail_reason=guardrail_reason,
        )
    if profile == "fast":
        fast.record_synthesis(memory, synthesized=synthesize, **signals)
    elif rich_signals is not None and memory is not None:
        memory.rich_cadence = rich_cadence.completed_lap(rich_signals, synth, reused)
    return rec, agent_outputs, timings


def _rejoin_from(capture: dict[str, Any]) -> Any:
    """The PIT EXIT readout for this lap, or ``None`` when there is none to make.

    ``None`` covers both absences and they are the same absence to a reader: the
    legacy seconds path ran, so nothing was deposited, or the projection ran with
    no rival carrying a usable gap. Neither is a position, and a surface renders
    an idle state rather than inventing one.
    """
    if not capture:
        return None
    return project_rejoin(
        capture["rival_states"],
        capture["pit_loss_s"],
        capture.get("current_position"),
    )


def _assemble_agent_outputs(
    *,
    rejoin: Any = None,
    pace_out: Any,
    tire_out: Any,
    situation_out: Any,
    radio_out: Any,
    pit_out: Any,
    regulation_context: str,
    rag_dict: dict[str, Any] | None,
    active: Any,
    guardrail_reason: str | None,
) -> dict[str, Any]:
    """Build the per-agent outputs dict consumers (arcade dashboard) render.

    The key set is identical to arcade's historical contract
    (``strategy_pipeline.py``) so its formatters keep working the day it delegates,
    plus ``guardrail_reason`` (``None`` in rich mode, populated in no-llm mode).
    """
    outputs = {
        "pace_out": pace_out,
        "tire_out": tire_out,
        "situation_out": situation_out,
        "radio_out": radio_out,
        "pit_out": pit_out,
        "regulation_context": regulation_context,
        "rag": rag_dict,
        "active": list(active),
        "guardrail_reason": guardrail_reason,
        # Where a stop taken on this lap puts us, or None. It rides here rather
        # than on `StrategyRecommendation` because the fourteen fields of that
        # model are frozen (#1046 schema v2), and rather than inside
        # `scenario_scores` because that dict is iterated key by key into the
        # LLM prompt and flattened to floats on the wire: an extra entry there
        # becomes a phantom fifth candidate in one place and a crash in another.
        "pit_exit": rejoin,
    }
    return outputs


def _build_default_lap_state(
    race_state: RaceState,
    laps_df: pd.DataFrame,
    *,
    race_laps: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Build the minimal ``lap_state`` every sub-agent expects from a bare RaceState.

    Lifted verbatim from ``src/arcade/strategy_pipeline._build_default_lap_state``
    (itself a mirror of the orchestrator's inline fallback). The engine is now the
    single non-orchestrator home for it; arcade's copy is deleted when it delegates.
    The parity test's ``lap_state=None`` case guards this against the orchestrator's
    inline block.

    ``laps_df`` is expected to already be scoped to a single GP by the time this runs
    (``run_lap`` calls ``_scope_laps_to_gp(..., race_state)`` BEFORE dispatching to
    ``_run_rich``/``run_no_llm_lap``, #465) — otherwise ``gp_name``/``year`` below read
    ``iloc[0]`` of a season-wide frame and can pick a GP unrelated to ``race_state``.
    """
    lap_row = laps_df
    if not laps_df.empty:
        driver_rows = laps_df[laps_df["Driver"] == race_state.driver]
        lap_row = driver_rows[driver_rows["LapNumber"] == race_state.lap]
    # The featured data can start at lap two. Static session metadata is still known.
    if race_laps is None:
        race_laps = laps_df
    year = season_of(race_laps)
    gp_name = ""
    if "GP_Name" in race_laps and not race_laps.empty:
        gp_name = str(race_laps["GP_Name"].iloc[0])
    stint = 1
    if not lap_row.empty:
        raw_stint = lap_row["Stint"].iloc[0]
        stint = int(raw_stint) if pd.notna(raw_stint) else None
    team = str(lap_row["Team"].iloc[0]) if not lap_row.empty and "Team" in lap_row else "Unknown"
    lap_state = {
        "lap_number": race_state.lap,
        "driver": {
            "driver": race_state.driver,
            # None, not 0. This is the synthetic lap state built when no real one
            # exists, so the car number is genuinely unknown, and 0 is a value the
            # model can also legitimately find: it sorts below every real number
            # (1-81) and sends each DriverNumber split down its left branch. A
            # PRESENT key set to 0 also defeats the consumer's `.get`, which is why
            # fixing the reader alone was not enough (W-F2).
            "driver_number": None,
            "team": team,
            "position": race_state.position,
            "compound": race_state.compound,
            "tyre_life": race_state.tyre_life,
            "stint": stint,
            # A RaceState carries no lap history, so the stint's opening TyreLife is
            # genuinely unknowable here. None makes N06 emit NaN FuelEffect plus a
            # warning, which is in-distribution (2% of the training parquet is null)
            # and cannot be mistaken for a reading. Keep in lockstep with the same
            # key in strategy_orchestrator's lap_state fallback (#446).
            "stint_baseline_tyre_life": None,
            "lap_time_s": None,
            "speed_st": 300.0,
            "fuel_load": 1 - race_state.lap / max(race_state.total_laps, 1),
        },
        "session_meta": {
            "gp_name": gp_name,
            "gp": gp_name,
            "year": year,
            "driver": race_state.driver,
            "team": team,
            "total_laps": race_state.total_laps,
        },
        "weather": {
            "air_temp": race_state.air_temp,
            "track_temp": race_state.track_temp,
            "rainfall": race_state.rainfall,
            "humidity": 50.0,
        },
        "rivals": [],
    }
    return lap_state
