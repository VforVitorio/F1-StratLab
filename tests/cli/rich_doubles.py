"""Deterministic provider responses for the protected and candidate rich runners."""

from __future__ import annotations

import re
import socket
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from functools import partial, wraps
from threading import local
from typing import TYPE_CHECKING, Literal, NoReturn, ParamSpec, TypeVar
from unittest.mock import patch

if TYPE_CHECKING:
    from src.agents.pit_strategy_agent import PitStrategyOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.rag_agent import RegulationContext
    from src.agents.strategy_orchestrator import _LLMSynthesis
    from src.agents.tire_agent import TireOutput

    ProviderOutput = (
        TireOutput
        | RaceSituationOutput
        | PitStrategyOutput
        | RadioOutput
        | RegulationContext
        | _LLMSynthesis
    )

Role = Literal["N26", "N27", "N28", "N29", "N30", "N31"]
Output = TypeVar("Output", bound="ProviderOutput")
Parameters = ParamSpec("Parameters")
LAPS = (5, 6, 7)
PIT_LAP = 6
REGULATION = "Fixture summary for an ordinary Safety Car period."
PASSAGE = "Fixture passage scoped to an ordinary Safety Car period."
ARTICLE = "Article 55.8"
_PROMPT_LAP = re.compile(r"^  Driver: [A-Z]{3} \| Lap: (\d+)/\d+$", re.MULTILINE)


@dataclass(frozen=True)
class RichCall:
    """A provider role's typed response and the original text request, if any."""

    lap: int
    role: Role
    output: ProviderOutput
    request: str | None = None


@dataclass
class RichEvidence:
    """Collect calls and keep blocked attempts visible after the CLI catches them."""

    calls: list[RichCall] = field(default_factory=list)
    client_attempts: list[str] = field(default_factory=list)
    network_attempts: list[str] = field(default_factory=list)
    unexpected_calls: list[str] = field(default_factory=list)
    attempted_roles: list[Role] = field(default_factory=list)

    @property
    def counts(self) -> Counter[tuple[int, Role]]:
        """Count by lap and role independently of agent scheduling."""
        return Counter((call.lap, call.role) for call in self.calls)

    def _record(self, lap: int, role: Role, output: Output, request: str | None = None) -> Output:
        self.calls.append(RichCall(lap, role, output, request))
        return output

    def _track(
        self, role: Role
    ) -> Callable[[Callable[Parameters, Output]], Callable[Parameters, Output]]:
        def decorate(double: Callable[Parameters, Output]) -> Callable[Parameters, Output]:
            @wraps(double)
            def invoke(*args: Parameters.args, **kwargs: Parameters.kwargs) -> Output:
                self.attempted_roles.append(role)
                try:
                    return double(*args, **kwargs)
                except Exception as error:
                    self.unexpected_calls.append(f"{role} {type(error).__name__}: {error}")
                    raise

            return invoke

        return decorate

    def _check_clean(self) -> None:
        attempts = Counter(self.attempted_roles)
        recorded = Counter(call.role for call in self.calls)
        if (
            self.client_attempts
            or self.network_attempts
            or self.unexpected_calls
            or attempts != recorded
        ):
            raise AssertionError(
                f"Rich doubles blocked clients={self.client_attempts}, "
                f"network={self.network_attempts}, calls={self.unexpected_calls}, "
                f"attempts={attempts}, recorded={recorded}"
            )


def _block(attempts: list[str], name: str, *_args: object, **_kwargs: object) -> NoReturn:
    attempts.append(name)
    raise AssertionError(f"Rich doubles blocked {name}")


def _patch_network(stack: ExitStack, attempts: list[str]) -> None:
    for owner, names in (
        (
            socket,
            ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"),
        ),
        (socket.socket, ("connect", "connect_ex", "sendto", "sendmsg")),
    ):
        for name in names:
            if hasattr(owner, name):
                stack.enter_context(patch.object(owner, name, partial(_block, attempts, name)))


def _agent_doubles(evidence: RichEvidence) -> tuple[dict[str, Callable], Callable]:
    from src.agents.pit_strategy_agent import PitStrategyOutput
    from src.agents.race_situation_agent import RaceSituationOutput
    from src.agents.radio_agent import RadioOutput
    from src.agents.rag_agent import RegulationContext
    from src.agents.strategy_orchestrator import _LLMSynthesis
    from src.agents.tire_agent import TireOutput
    from src.rag.retriever import RegulationChunk

    # N30 gets a question and year, with no lap field. N29 runs on the same
    # caller thread immediately before conditional dispatch and supplies the lap.
    current = local()

    def checked_lap(lap: object, role: Role) -> int:
        allowed = (PIT_LAP,) if role in ("N28", "N30") else LAPS
        if type(lap) is not int or lap not in allowed:
            raise AssertionError(f"unexpected lap {lap!r}")
        return lap

    @evidence._track("N26")
    def tire(state: dict, _frame: object) -> TireOutput:
        lap = checked_lap(state.get("lap_number"), "N26")
        compound = state["driver"]["compound"]
        tyre_life = state["driver"]["tyre_life"]
        gp_name = state["session_meta"]["gp_name"]
        if not isinstance(compound, str) or type(tyre_life) is not int:
            raise TypeError("expected a string compound and integer tyre_life")
        if not isinstance(gp_name, str):
            raise TypeError("expected a string gp_name")
        cliff = (1.0, 2.0, 3.0) if lap == PIT_LAP else (20.0, 22.0, 24.0)
        output = TireOutput(
            compound=compound,
            current_tyre_life=tyre_life,
            deg_rate=0.1,
            laps_to_cliff_p10=cliff[0],
            laps_to_cliff_p50=cliff[1],
            laps_to_cliff_p90=cliff[2],
            gp_name=gp_name,
            cumulative_deg_s=0.4,
            deg_cost_s=0.4,
            reasoning=f"Tire fixture for lap {lap}.",
        )
        return evidence._record(lap, "N26", output)

    @evidence._track("N27")
    def situation(state: dict, _frame: object) -> RaceSituationOutput:
        lap = checked_lap(state.get("lap_number"), "N27")
        safety_car = lap == PIT_LAP
        output = RaceSituationOutput(
            overtake_prob=0.0 if safety_car else 0.1,
            sc_prob_3lap=float(safety_car),
            gap_ahead_s=None,
            pace_delta_s=0.2,
            reasoning=f"Situation fixture for lap {lap}.",
            sc_currently_active=safety_car,
            vsc_active=False,
        )
        return evidence._record(lap, "N27", output)

    @evidence._track("N29")
    def radio(state: dict, _frame: object) -> RadioOutput:
        lap = checked_lap(state.get("lap"), "N29")
        current.lap = lap
        return evidence._record(lap, "N29", RadioOutput(reasoning=f"Radio fixture for lap {lap}."))

    @evidence._track("N28")
    def pit(state: dict, _frame: object) -> PitStrategyOutput:
        lap = checked_lap(state.get("lap_number"), "N28")
        output = PitStrategyOutput(
            action="PIT_NOW",
            recommended_lap=lap,
            compound_recommendation="HARD",
            stop_duration_p05=2.2,
            stop_duration_p50=2.8,
            stop_duration_p95=3.8,
            undercut_prob=0.5,
            undercut_target=None,
            sc_reactive=True,
            reasoning=f"Pit fixture for lap {lap}.",
        )
        return evidence._record(lap, "N28", output)

    @evidence._track("N30")
    def rag(question: str, year: int | None = None) -> RegulationContext:
        lap = checked_lap(getattr(current, "lap", None), "N30")
        if not isinstance(question, str):
            raise TypeError("expected a string regulation question")
        if type(year) is not int or year != 2025 or "Safety Car" not in question:
            raise AssertionError(f"unexpected lap {lap} query for {year}: {question}")
        chunk = RegulationChunk(PASSAGE, ARTICLE, "sporting", year, 0.9)
        output = RegulationContext(question, REGULATION, chunks=[chunk], articles=[ARTICLE])
        return evidence._record(lap, "N30", output, question)

    class Synthesis:
        @evidence._track("N31")
        def invoke(self, prompt: str) -> _LLMSynthesis:
            match = _PROMPT_LAP.search(prompt)
            lap = checked_lap(int(match[1]) if match else None, "N31")
            if lap != getattr(current, "lap", None):
                raise AssertionError(f"prompt lap {lap} disagrees with the N29 input")
            current.lap = None
            output = _LLMSynthesis(
                action="PIT_NOW" if lap == PIT_LAP else "STAY_OUT",
                reasoning=f"Synthesis fixture for lap {lap}.",
                confidence=0.7,
                pace_mode="NEUTRAL",
                risk_posture="BALANCED",
            )
            return evidence._record(lap, "N31", output, prompt)

    return {
        "run_tire_agent_from_state": tire,
        "run_race_situation_agent_from_state": situation,
        "run_radio_agent_from_state": radio,
        "run_pit_strategy_agent_from_state": pit,
        "run_rag_agent": rag,
    }, Synthesis


@contextmanager
def install_rich_doubles() -> Iterator[RichEvidence]:
    """Install before runner imports in a fresh process with local data configured."""
    evidence = RichEvidence()
    with ExitStack() as stack:
        _patch_network(stack, evidence.network_attempts)
        import openai
        from langchain_openai import ChatOpenAI

        for name, client_class in (
            ("ChatOpenAI", ChatOpenAI),
            ("OpenAI", openai.OpenAI),
            ("AsyncOpenAI", openai.AsyncOpenAI),
        ):
            reject_client = partial(_block, evidence.client_attempts, name)
            stack.enter_context(patch.object(client_class, "__init__", reject_client))

        from src.agents import strategy_orchestrator as orchestrator
        from src.strategy.inference import engine

        agents, synthesis = _agent_doubles(evidence)
        for name, replacement in agents.items():
            stack.enter_context(patch.object(orchestrator, name, replacement))
        # The comparison harness also runs against older source checkouts.
        if hasattr(engine, "run_always_on"):
            from src.strategy.inference import direct_conditional, direct_models

            def direct(callback):
                def invoke(*args, profile, **kwargs):
                    assert profile == "rich"
                    return callback(*args, **kwargs)

                return invoke

            for owner, name, original in (
                (direct_models, "run_tire", "run_tire_agent_from_state"),
                (direct_models, "run_situation", "run_race_situation_agent_from_state"),
                (direct_conditional, "run_radio", "run_radio_agent_from_state"),
                (direct_conditional, "run_pit", "run_pit_strategy_agent_from_state"),
                (direct_conditional, "run_rag", "run_rag_agent"),
            ):
                stack.enter_context(patch.object(owner, name, direct(agents[original])))
        stack.enter_context(patch.object(engine, "_get_orchestrator_llm", synthesis))

        yield evidence
        evidence._check_clean()
