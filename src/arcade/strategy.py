"""Arcade-local strategy driver.

Runs the full N31 multi-agent pipeline in a background thread against the
same ``RaceReplayEngine`` + featured-laps parquet the backend SSE endpoint
uses, and mutates a shared ``StrategyState`` so ``F1ArcadeView.on_draw``
and the dashboard subprocess can pick up the latest ``LapDecision`` plus
every raw sub-agent output without blocking. The arcade no longer depends
on the FastAPI backend at runtime: it owns its own simulation loop, which
keeps the backend's own SSE consumers (the webapp) isolated from any arcade
change.

Lap loop order matches ``backend/services/simulation/simulator.py::simulate_race``
(the SSE producer). Kept separate so edits to the arcade path cannot
regress the webapp consumers that still depend on the backend.
"""

from __future__ import annotations

import logging
import math
import os
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import pandas as pd

from src.arcade import strategy_context, strategy_policy, strategy_setup
from src.arcade.config import (
    ACCENT,
    DANGER,
    INFO,
    SUCCESS,
    TEXT_SECONDARY,
    WARNING,
)
from src.f1_strat_manager.plan_selection import PlanSelection, PlanSelectionError, plan_scope
from src.f1_strat_manager.profiles import replay_profile
from src.f1_strat_manager.provider import resolve_launch_provider

logger = logging.getLogger(__name__)


# --- DTOs -----------------------------------------------------------------


@dataclass(frozen=True)
class SimulateRequestDTO:
    """Payload for the simulate endpoint. Mirrors `SimulateRequest` Pydantic
    in `src/telemetry/backend/api/v1/endpoints/strategy.py` without importing
    from the backend package."""

    year: int
    gp: str
    driver: str
    team: str
    driver2: str | None = None
    lap_range: tuple[int, int] | None = None
    risk_tolerance: float = 0.5
    no_llm: bool = False
    provider: str | None = None
    interval_s: float = 0.0


@dataclass(frozen=True)
class StartEventDTO:
    """The run's fixed metadata, emitted once before the first lap.

    ``driver2`` used to sit here, carrying the launch rival's code onto the
    wire, and nothing on either window rendered it (#1052). The rival identity
    a consumer needs is `arcade.driver_rival` on every tick, which since
    schema v2 names one of twenty spans rather than one of two roles. The
    request still carries a `driver2`: that is the arcade's own pick, an input
    rather than a published fact.
    """

    gp: str = ""
    year: int = 0
    driver: str = ""
    team: str = ""
    lap_start: int = 1
    lap_end: int = 0
    total_laps: int = 0
    no_llm: bool = False
    provider: str = ""


@dataclass(frozen=True)
class PerAgentOutputsDTO:
    """Raw per-agent outputs for one lap, ready to be rendered by the
    dashboard. Each field is the dict form of the corresponding agent
    dataclass (``PaceOutput``, ``TireOutput``, ``RaceSituationOutput``,
    ``RadioOutput``, ``PitStrategyOutput``), obtained via
    ``dataclasses.asdict`` so the DTO stays pure-Python and
    JSON-serialisable without pulling ``src/agents/`` types into the
    dashboard process.

    ``regulation_context`` is the string from N30 RAG (empty when the
    agent did not fire). ``rag`` is the structured form of the same
    output (``question`` / ``answer`` / ``articles`` / ``chunks``) used
    by the dashboard's RAG card to render article references and the
    full chunk transcripts on hover; ``None`` when the agent did not
    fire. ``active`` lists the conditional agents routed this lap so
    the dashboard can dim the cards that are idle.
    """

    pace: dict[str, Any] | None = None
    tire: dict[str, Any] | None = None
    situation: dict[str, Any] | None = None
    radio: dict[str, Any] | None = None
    pit: dict[str, Any] | None = None
    regulation_context: str = ""
    rag: dict[str, Any] | None = None
    active: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LapDecisionDTO:
    """One lap's decision, as the wire carries it.

    **What this deliberately does NOT copy from ``StrategyRecommendation``, and
    why (#1046).** That object has fourteen fields and this takes ten. The four
    it leaves behind used to stop here silently, which reads as an oversight
    rather than a decision:

    - ``contingencies`` and ``key_risks`` ARRIVED with #1048's schema bump, which is
      what this paragraph used to promise. ``contingencies`` is the one the
      orchestrator memory audit calls load-bearing, and it is invisible in
      ``reasoning``, which is why it was given its own field instead of being left
      to the model's prose. They are carried as plain dicts and strings rather than
      as the orchestrator's ``Contingency`` model: the wire is JSON and the DTO is
      what ``asdict`` walks.
    - ``expected_stint_end`` stays out. The PLAN timeline already draws the stint
      boundary from ``pit_lap_target``, and a second source for one number on one
      surface is the twin shape this repo pays for most.
    - ``target_lap_time_s`` stays out. Under a safety car the rail sets it to
      ``None`` by Art. 55.7, because N06 predicts green-flag pace and publishing a
      target above the delta sends the driver at a penalty. A field whose absence
      is the load-bearing case needs a designed rendering before it is worth
      carrying, and nothing on either window asks for it.

    **What it stopped carrying.** ``agent_alerts`` was a list of intent
    strings flattened out of ``radio_out.alerts`` for a Qt dashboard retired in
    ``7ea6a7a6``; it was a lossy copy of ``per_agent.radio.alerts``, which the same
    tick carries in full and which the RADIO console actually renders (#1040).
    """

    lap_number: int = 0
    compound: str = ""
    tyre_life: int = 0
    position: int = 0
    lap_time_s: float | None = None
    gap_ahead_s: float = 0.0
    action: str = "STAY_OUT"
    confidence: float = 0.0
    reasoning: str = ""
    scenario_scores: dict[str, float] = field(default_factory=dict)
    # Optional tactical fields (LLM mode only):
    pace_mode: str | None = None
    risk_posture: str | None = None
    pit_lap_target: int | None = None
    compound_next: str | None = None
    undercut_target: str | None = None
    # Conditional branches the orchestrator planned for upcoming laps, as plain
    # dicts (`trigger`, `switch_to`, `priority`, `rationale`), plus the risks it
    # chose to flag. Both are decision content that stopped at this boundary
    # until schema v2 (#1046).
    contingencies: list[dict[str, Any]] = field(default_factory=list)
    key_risks: list[str] = field(default_factory=list)
    guardrail_reason: str | None = None
    # Where a stop taken on this lap puts us, as a plain dict for the same
    # reason `contingencies` is one: the wire is JSON and `asdict` walks this
    # DTO. `None` when the projection did not run or found no traffic, which is
    # an absence the windows render as an idle card rather than as a position.
    #
    # A field of its own, never a fifth entry in `scenario_scores`: that dict is
    # iterated key by key into the orchestrator's LLM prompt (a stray key
    # becomes a phantom candidate), flattened to `{str: float}` on the wire (a
    # dict entry is silently dropped), and read by `_scoreable` with `.get`
    # (a numeric entry raises and kills the lap).
    pit_exit: dict[str, Any] | None = None
    # Raw per-agent outputs (populated by the arcade-local pipeline so the
    # dashboard can render predicted vs actual, CI bounds, cliff percentiles
    # and every other model detail that used to live only in the CLI panel).
    per_agent: PerAgentOutputsDTO | None = None
    # DecisionMemory prompt block as it was BEFORE this lap's pipeline call
    # (None on lap 1 or the no-llm profile, where no prompt is built at all)
    # and whether this lap's action differs from the previous one. The block
    # never shows up in `reasoning` even when it changes the call, so the
    # dashboard renders it directly rather than relying on the LLM to narrate
    # its own continuity.
    memory_block: str | None = None
    plan_changed: bool = False


# --- Shared state ---------------------------------------------------------


@dataclass
class StrategyState:
    """Mutable handoff between connector thread and render thread.

    Access is guarded by `_lock`; the render side takes the lock only for a
    fraction of a frame to snapshot `latest` + `error`."""

    start: StartEventDTO | None = None
    latest: LapDecisionDTO | None = None
    history: list[LapDecisionDTO] = field(default_factory=list)
    error: str | None = None
    finished: bool = False
    wake_state: str = ""
    manual_override: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def snapshot(self) -> tuple[LapDecisionDTO | None, str | None, bool]:
        with self._lock:
            return self.latest, self.error, self.finished

    def toggle_manual_override(self) -> bool:
        """Toggle the user override and return its new state."""
        with self._lock:
            self.manual_override = not self.manual_override
            if self.manual_override:
                self.wake_state = "awake · manual override"
            return self.manual_override

    def snapshot_dict(self, history_tail: int = 30) -> dict:
        """JSON-serialisable view consumed by the dashboard over the TCP stream.

        ``latest`` carries the full ``LapDecisionDTO`` including the raw
        per-agent outputs so the dashboard can render predicted-vs-actual,
        cliff percentiles, overtake/SC probabilities, etc. ``history_tail``
        strips ``per_agent`` from each past decision to keep the wire
        payload small (charts accumulate their own per-agent history from
        successive ``latest`` updates; the backend does not need to
        replay 30 copies of the dataclass on every broadcast).
        """
        with self._lock:
            return {
                "start": asdict(self.start) if self.start is not None else None,
                "latest": asdict(self.latest) if self.latest is not None else None,
                "history_tail": [
                    {k: v for k, v in asdict(d).items() if k != "per_agent"}
                    for d in self.history[-history_tail:]
                ],
                "error": self.error,
                "finished": self.finished,
                "wake_state": self.wake_state,
            }


# --- Connector ------------------------------------------------------------


class SimConnector(threading.Thread):
    """Arcade-local strategy driver.

    Owns a background thread that iterates the same ``RaceReplayEngine``
    the backend uses, builds a ``RaceState`` per lap, invokes
    ``run_strategy_pipeline`` (verbose wrapper that returns both the
    synthesised ``StrategyRecommendation`` and every raw sub-agent
    output), and pushes the merged decision into ``StrategyState`` so
    the arcade replay panel and the dashboard subprocess both get the
    full model telemetry without the arcade depending on the FastAPI
    backend at runtime.

    Class name kept for backwards-compatibility with ``F1ArcadeView``'s
    wiring (``self._strategy_connector = SimConnector(...)``); that call
    site does not need to know the driver is now local.
    """

    daemon = True

    def __init__(
        self,
        request: SimulateRequestDTO,
        state: StrategyState,
        backend_url: str = "",  # kept for backwards compat, unused
        current_lap_provider: Callable[[], int] | None = None,
        plan_selection: PlanSelection | None = None,
    ) -> None:
        super().__init__(name="SimConnector")
        self._request = request
        self._provider = request.provider
        self._plan = None
        if request.provider == "chatgpt" and not request.no_llm:
            if not isinstance(plan_selection, PlanSelection):
                raise PlanSelectionError("Select a ChatGPT account and model before launch.")
            self._plan = plan_selection
        self._state = state
        self._stop_event = threading.Event()
        self._manual_wake_event = threading.Event()
        # Optional callback the arcade view supplies to publish the lap the
        # user is currently watching.  When set, the lap loop blocks until
        # arcade catches up before kicking the agents, so pausing the
        # replay also pauses the agentic flow.  When ``None`` (e.g. CLI
        # smoke tests) the loop runs as fast as the LLM allows, preserving
        # pre-existing behaviour.
        self._current_lap_provider = current_lap_provider
        # One memory per replay, shared across eligible laps.
        from src.strategy.inference.decision_memory import DecisionMemory

        self._memory = DecisionMemory()

    def stop(self) -> None:
        """Cancel pending laps and prevent publication after this call returns."""
        with self._state._lock:
            self._stop_event.set()

    def toggle_manual_override(self) -> bool:
        """Toggle the override through the connector's serialized control path."""
        enabled = self._state.toggle_manual_override()
        if enabled:
            self._manual_wake_event.set()
        else:
            self._manual_wake_event.clear()
        return enabled

    def _wait_for_arcade(self, target_lap: int, poll_interval_s: float = 0.2) -> bool:
        """Block until the arcade replay's current lap reaches ``target_lap``.

        Returns ``True`` when the wait succeeded (arcade caught up or no
        provider was wired) and ``False`` when ``stop()`` was called while
        the loop was waiting; the caller propagates that as a clean exit.
        Polls instead of using a condition variable because the arcade
        view's frame index is read from a different thread without a lock
        and only lap-level granularity is needed, not frame-level.
        """
        if self._current_lap_provider is None:
            return True
        while self._current_lap_provider() < target_lap:
            if self._stop_event.wait(poll_interval_s):
                return False
        return True

    def _wait_for_dormant_progress(self, lap_num: int, poll_interval_s: float = 0.2) -> bool:
        """Wait for the replay to advance, or let a manual wake reuse this lap."""
        if self._current_lap_provider is None:
            return False
        while self._current_lap_provider() <= lap_num:
            if self._manual_wake_event.is_set():
                return True
            if self._stop_event.wait(poll_interval_s):
                return False
        return False

    def _set_wake_state(self, value: str) -> None:
        with self._state._lock:
            if value.startswith("dormant") and self._state.latest is not None:
                source = self._memory.last_rich_synthesis_lap
                if source is not None and source != self._state.latest.lap_number:
                    value += f" · N31 explanation from L{source}"
            self._state.wake_state = value

    def _manual_override_enabled(self) -> bool:
        with self._state._lock:
            return self._state.manual_override

    def run(self) -> None:
        """Drive the local strategy loop and capture fatal errors.

        Top-level ``try`` turns any exception escaping ``_drive_pipeline``
        into a ``state.error`` message instead of killing the thread
        silently (the replay panel / dashboard need to surface the
        failure to the user)."""
        try:
            if self._plan is None:
                self._drive_pipeline()
            else:
                with plan_scope(self._plan):
                    self._drive_pipeline()
        except Exception as exc:
            logger.exception("Arcade strategy driver crashed: %s", exc)
            self._set_error(f"driver error: {exc}")

    def _drive_pipeline(self) -> None:
        """One-shot replay loop: load data, emit start, iterate laps."""
        self._provider = resolve_launch_provider(
            self._request.provider, no_llm=self._request.no_llm
        )
        if self._provider == "chatgpt" and self._plan is None:
            raise PlanSelectionError("Missing ChatGPT launch selection.")

        if not strategy_setup.featured_path(self._request.year).is_file():
            self._set_error(f"laps_featured_{self._request.year}.parquet missing")
            return

        race_dir = strategy_setup.resolve_race_dir(self._request.year, self._request.gp)
        if not race_dir.exists():
            self._set_error(f"race dir missing: {race_dir.name}")
            return

        from src.simulation.replay_engine import RaceReplayEngine

        engine = RaceReplayEngine(
            race_dir,
            driver_code=self._request.driver,
            team=self._request.team,
            interval_seconds=self._request.interval_s,
        )

        lap_start = self._request.lap_range[0] if self._request.lap_range else 1
        lap_end = self._request.lap_range[1] if self._request.lap_range else engine.total_laps
        self._emit_start(lap_start, lap_end, engine.total_laps)

        self._set_error("Warming up strategy models…")
        if self._provider and os.getenv("F1_STRAT_COMPUTE_WARMUP") == "1":
            from src.arcade.strategy_pipeline import _lap_provider

            with _lap_provider(self._provider, no_llm=False):
                laps_df = strategy_setup.prepare_laps(self._request.year, no_llm=False)
        else:
            laps_df = strategy_setup.prepare_laps(self._request.year, no_llm=self._request.no_llm)
        if self._stop_event.is_set():
            self._set_error(None)
            return
        self._set_error("Loading radio corpus…")
        runner = strategy_setup.load_radio_corpus(
            self._request.year,
            self._request.gp,
            laps_df,
            self._stop_event.is_set,
            self._request.driver if self._current_lap_provider is not None else None,
        )
        self._set_error(None)
        if self._stop_event.is_set():
            return
        context = strategy_context.ReplayContext(runner)
        if self._request.no_llm:
            self._set_wake_state("dormant · awaiting admissible stop")
        else:
            self._set_wake_state(self._online_wake_state())

        for lap_state in engine.replay():
            if self._stop_event.is_set():
                return
            lap = int(lap_state.get("lap_number") or 0)
            if lap > lap_end:
                break
            if lap < lap_start:
                # Earlier messages can keep a Safety Car active inside the selected range.
                try:
                    context.collect(lap)
                except Exception as exc:
                    logger.warning("Lap %d context preparation failed: %s", lap, exc)
                continue
            if not self._wait_for_arcade(lap):
                return
            try:
                events = context.collect(lap)
            except Exception as exc:
                logger.exception("Lap %d context preparation failed: %s", lap, exc)
                self._set_error(f"lap {lap}: {exc}")
                continue
            ready = self._ready_for_inference(lap_state, engine.total_laps, context.sc_active)
            # A seek or manual wake can release a wait at the same time as stop().
            if self._stop_event.is_set():
                return
            if not ready:
                continue
            try:
                self._step_once(laps_df, lap_state, events)
            except Exception as exc:
                logger.exception("Lap %d pipeline failed: %s", lap, exc)
                self._set_error(f"lap {lap}: {exc}")
                if self._provider == "chatgpt":
                    from src.agents.strategy_orchestrator import is_terminal_plan_error

                    if is_terminal_plan_error(exc):
                        break

        with self._state._lock:
            if self._stop_event.is_set():
                return
            self._state.finished = True
        logger.info("Arcade strategy driver finished (lap_end=%d)", lap_end)

    def _set_error(self, message: str | None) -> None:
        with self._state._lock:
            self._state.error = message

    def _online_wake_state(self) -> str:
        """Identify the source lap of an explanation beside live scores."""
        profile = replay_profile(no_llm=False)
        if profile == "rich" and os.getenv("F1_STRAT_RICH_CADENCE") == "1":
            lap = self._memory.last_rich_synthesis_lap
            return f"awake · N31 explanation from L{lap}" if lap else "awake · rich profile"
        return f"awake · {profile} profile ungated"

    def _ready_for_inference(
        self, lap_state: dict[str, Any], total_laps: int, sc_active: bool
    ) -> bool:
        """Synchronize the wake policy with playback and manual activation."""
        lap = int(lap_state.get("lap_number") or 0)
        displayed = self._current_lap_provider() if self._current_lap_provider is not None else None
        if strategy_policy.is_stale(lap, displayed):
            self._set_wake_state("dormant · stale lap")
            return False
        skip = strategy_policy.lap_skip_reason(lap_state.get("driver", {}))
        if skip is not None:
            logger.info("Lap %d skipped (%s): no strategy pipeline call", lap, skip)
            self._set_wake_state(f"dormant · {skip}")
            return False
        if not self._request.no_llm:
            self._set_wake_state(self._online_wake_state())
            return True

        reason = strategy_policy.wake_reason(
            lap_state,
            total_laps,
            sc_active=sc_active,
            manual_override=self._manual_override_enabled(),
        )
        if reason is None:
            self._set_wake_state("dormant · no admissible stop")
            if not self._wait_for_dormant_progress(lap) or not self._manual_override_enabled():
                return False
            self._manual_wake_event.clear()
            reason = "manual override"
        self._set_wake_state(f"awake · {reason}")
        return True

    def _step_once(
        self, laps_df: pd.DataFrame, lap_state: dict[str, Any], context: strategy_context.LapContext
    ) -> None:
        """Publish a successful decision with its pre-inference memory snapshot."""
        from src.arcade.strategy_pipeline import run_strategy_pipeline

        race_state = strategy_context.race_state_for_lap(
            lap_state, self._request.risk_tolerance, context
        )
        if self._stop_event.is_set():
            return
        # Captured BEFORE the pipeline call: this is the block as the model
        # actually saw it. `record()` below mutates the accumulator, so reading
        # it after would show this lap's own decision back to the dashboard
        # instead of the plan the model was given.
        memory_block = self._memory.block()
        rec, agent_outputs = run_strategy_pipeline(
            race_state,
            laps_df,
            lap_state,
            memory=self._memory,
            no_llm=self._request.no_llm,
            provider=self._provider,
        )
        self._memory.record(race_state.lap, rec)
        synthesis_lap = self._memory.last_rich_synthesis_lap
        if synthesis_lap is not None and synthesis_lap != race_state.lap:
            # No prompt was sent on this lap.
            memory_block = None
        plan_changed = self._memory.last_call_changed()
        lap_time_s = lap_state.get("driver", {}).get("lap_time_s")
        decision = _build_decision(
            rec, race_state, lap_time_s, agent_outputs, memory_block, plan_changed
        )
        with self._state._lock:
            if self._stop_event.is_set():
                return
            self._state.latest = decision
            if synthesis_lap is not None:
                self._state.wake_state = self._online_wake_state()
            self._state.history.append(decision)
            self._state.error = None

    def _emit_start(self, lap_start: int, lap_end: int, total_laps: int) -> None:
        with self._state._lock:
            self._state.start = StartEventDTO(
                gp=self._request.gp,
                year=self._request.year,
                driver=self._request.driver,
                team=self._request.team,
                lap_start=lap_start,
                lap_end=lap_end,
                total_laps=total_laps,
                no_llm=self._request.no_llm,
                provider=self._provider or "",
            )
            self._state.wake_state = "inactive · starting"
            self._state.error = None
        logger.info(
            "Arcade strategy driver started: %s %d %s (laps %d-%d)",
            self._request.gp,
            self._request.year,
            self._request.driver,
            lap_start,
            lap_end,
        )


# --- Helpers exposed to the panel ----------------------------------------


_ACTION_STYLE: dict[str, tuple[tuple[int, int, int], str]] = {
    "STAY_OUT": (SUCCESS, "STAY OUT"),
    "PIT_NOW": (ACCENT, "PIT NOW"),
    "UNDERCUT": (WARNING, "UNDERCUT"),
    "OVERCUT": (WARNING, "OVERCUT"),
    "ALERT": (INFO, "ALERT"),
    "DNF": (TEXT_SECONDARY, "DNF"),
    "ERROR": (DANGER, "ERROR"),
}


def classify_action(action: str) -> tuple[tuple[int, int, int], str]:
    """Map a raw action string to (colour, display-label) for the badge.

    ``action`` was typed as a plain ``str`` but neither this function's original
    body nor its theme.py twin (deduplicated 2026-08-01) actually guarded a
    ``None`` -- both called ``.upper()`` on it unguarded as the dict lookup key
    and crashed identically. Current callers normalize missing actions before
    lookup, but the signature invites ``None``, so the function keeps its own
    guard rather than leaving a latent crash for a future caller.
    """
    action = (action or "--").upper()
    return _ACTION_STYLE.get(action, (ACCENT, action))


# --- Private helpers -----------------------------------------------------


def _normalize_scores(raw: Any) -> dict[str, float]:
    """Flatten ``{"stay_out": {"score": 0.7}, ...}`` or ``{"STAY_OUT": 0.7}``.

    MC simulation returns the nested form; the orchestrator re-attaches it
    to ``StrategyRecommendation.scenario_scores`` without flattening. The
    dashboard wants a simple ``{UPPER: float}`` dict, so normalise here."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        key = str(k).upper()
        if isinstance(v, dict):
            v = v.get("score")
        # A candidate the projection engine declined to score arrives as None.
        # It used to become 0.0 here, which painted a full-height bar at the
        # zero line for a strategy that was never on the table: a numeric
        # sentinel by accident. Dropping the key instead leaves the dashboard
        # with three bars, and an absent bar cannot be misread as a score.
        if v is None:
            continue
        try:
            out[key] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def _dump_dataclass(obj: Any) -> dict[str, Any] | None:
    """Convert an agent-output dataclass to a plain dict, tolerating ``None``.

    ``dataclasses.asdict`` recurses into nested dataclasses, which is what
    the per-agent serialisation needs: ``PaceOutput``, ``TireOutput``,
    etc. turn into JSON-ready dicts without hand-written field mappings."""
    if obj is None:
        return None
    from dataclasses import asdict as _asdict
    from dataclasses import is_dataclass

    if is_dataclass(obj) and not isinstance(obj, type):
        return _asdict(obj)
    return obj if isinstance(obj, dict) else None


# N27 computes these two from the RCM stream for the lap it was asked about.
# The tick already carries `track_status_label`, decoded from FastF1 TrackStatus
# for the lap on screen by the arcade's own priority rule, and BOTH windows
# render that one. Publishing the agent's pair as well would put two sources for
# one fact on one desk, free to disagree, which is the shape this repo pays for
# most - so the wire carries the decoded signal and the agent keeps its own
# copy for its own reasoning (#1043).
#
# They are filtered HERE rather than deleted from `RaceSituationOutput`, because
# the pair is read across `src/agents/`: N27's own `sc_active` property, N28's
# routing branches, and the orchestrator's safety-car handling including the
# rail that nulls `target_lap_time_s` under Art. 55.7.
_SITUATION_FIELDS_OFF_THE_WIRE = ("sc_currently_active", "vsc_active")


def _situation_for_the_wire(situation_out: Any) -> dict[str, Any] | None:
    """Dump N27's output minus the neutralisation booleans the tick decodes itself."""
    dumped = _dump_dataclass(situation_out)
    if dumped is None:
        return None
    return {k: v for k, v in dumped.items() if k not in _SITUATION_FIELDS_OFF_THE_WIRE}


def _build_per_agent(agent_outputs: dict[str, Any]) -> PerAgentOutputsDTO:
    """Package the pipeline's intermediate outputs into a DTO the
    ``StrategyState`` can broadcast to the dashboard."""
    return PerAgentOutputsDTO(
        pace=_dump_dataclass(agent_outputs.get("pace_out")),
        tire=_dump_dataclass(agent_outputs.get("tire_out")),
        situation=_situation_for_the_wire(agent_outputs.get("situation_out")),
        radio=_dump_dataclass(agent_outputs.get("radio_out")),
        pit=_dump_dataclass(agent_outputs.get("pit_out")),
        regulation_context=str(agent_outputs.get("regulation_context") or ""),
        rag=agent_outputs.get("rag"),
        active=list(agent_outputs.get("active") or []),
    )


def _contingency_dicts(contingencies: Any) -> list[dict[str, Any]]:
    """Flatten the orchestrator's ``Contingency`` models into wire dicts.

    Four keys each: ``trigger``, ``switch_to``, ``priority``, ``rationale``.

    Both ITEM shapes are handled because the list can hold either, and a
    comprehension that assumed one would produce a payload of empty objects on
    the other without failing anywhere.

    **The fork that matters is one level up and it is the caller's**, not this
    function's. ``_build_decision`` reads every optional field with ``getattr``,
    so a dict-shaped ``rec`` would yield ``None`` for all of them, silently. That
    shape does not reach the arcade today - ``run_lap``'s contract is a real
    ``StrategyRecommendation`` on both the rich and the no-llm paths - and the
    day one does, the hole is at the call site rather than here.
    """
    packed: list[dict[str, Any]] = []
    for item in contingencies or []:
        if isinstance(item, dict):
            source = item
        else:
            source = {
                key: getattr(item, key, None)
                for key in ("trigger", "switch_to", "priority", "rationale")
            }
        packed.append(
            {
                key: str(source.get(key) or "")
                for key in ("trigger", "switch_to", "priority", "rationale")
            }
        )
    return packed


def _finite(value: Any) -> float | None:
    """A float the wire can carry, or None. NaN and inf are not numbers to JSON."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _pit_exit_payload(readout: Any) -> dict[str, Any] | None:
    """The rejoin readout as the plain dict the wire carries, or None.

    Flattened here rather than left as a nested dataclass so the wire shape is
    STATED, and so the golden that pins it (`tests/surfaces/
    test_arcade_wire_contract.py`) fails on a rename instead of silently
    following one. `contingencies` is flattened one line above for the same
    reason.

    A neighbour is `None` when there is no car on that side, which is a real
    state: rejoining into the lead has nothing ahead. It is never an empty dict,
    because a consumer would then read a driver code of "" and a gap of 0.0,
    and 0.0 is a gap the code can also legitimately find.
    """
    if readout is None:
        return None

    def _car(neighbour: Any) -> dict[str, Any] | None:
        if neighbour is None:
            return None
        return {"driver": str(neighbour.driver), "gap_s": _finite(neighbour.gap_s)}

    return {
        "slot": int(readout.slot),
        "from_position": int(readout.from_position) if readout.from_position else None,
        "band": int(readout.band),
        "ahead": _car(readout.ahead),
        "behind": _car(readout.behind),
        "rivals_used": int(readout.rivals_used),
    }


def _build_decision(
    rec: Any,
    race_state: Any,
    lap_time_s: float | None,
    agent_outputs: dict[str, Any],
    memory_block: str | None = None,
    plan_changed: bool = False,
) -> LapDecisionDTO:
    """Merge the synthesised ``StrategyRecommendation`` + raw agent outputs
    into the DTO consumed by ``StrategyState.history`` / the dashboard.

    ``contingencies`` is flattened to plain dicts because the wire is JSON and
    ``asdict`` walks this DTO: the orchestrator holds them as ``Contingency``
    models, which would not survive the trip typed anyway.

    ``memory_block`` / ``plan_changed`` come from ``DecisionMemory`` and are
    just carried onto the DTO here; the caller (``_step_once``) is the one
    that decides when each is captured relative to ``record()``.
    """
    return LapDecisionDTO(
        lap_number=race_state.lap,
        compound=str(race_state.compound),
        tyre_life=int(race_state.tyre_life),
        position=int(race_state.position),
        lap_time_s=float(lap_time_s) if lap_time_s else None,
        # The TCP wire contract pins this slot as float
        # (tests/surfaces/test_arcade_wire_contract.py) and #857 owns the wire's
        # future. 0.0 is the wire's existing absent-marker, kept AT THE BOUNDARY
        # on purpose - not a producer writing 0.0 back into the strategy path,
        # which is the defect #878 is about. Remove with the wire redesign.
        gap_ahead_s=(float(race_state.gap_ahead_s) if race_state.gap_ahead_s is not None else 0.0),
        action=str(getattr(rec, "action", "ERROR")),
        confidence=float(getattr(rec, "confidence", 0.0) or 0.0),
        reasoning=str(getattr(rec, "reasoning", "")),
        scenario_scores=_normalize_scores(getattr(rec, "scenario_scores", {})),
        pace_mode=getattr(rec, "pace_mode", None),
        risk_posture=getattr(rec, "risk_posture", None),
        pit_lap_target=getattr(rec, "pit_lap_target", None),
        compound_next=getattr(rec, "compound_next", None),
        undercut_target=getattr(rec, "undercut_target", None),
        contingencies=_contingency_dicts(getattr(rec, "contingencies", None)),
        key_risks=[str(risk) for risk in (getattr(rec, "key_risks", None) or [])],
        guardrail_reason=None,
        pit_exit=_pit_exit_payload(agent_outputs.get("pit_exit")),
        per_agent=_build_per_agent(agent_outputs),
        memory_block=memory_block,
        plan_changed=plan_changed,
    )
