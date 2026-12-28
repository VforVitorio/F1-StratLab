"""Check that the pit and synthesis prompts quote the selector and guard-rail thresholds."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

ROOT = Path(__file__).parent.parent.parent

pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="the prompts live in modules whose import builds agent configs from "
    "data/models/ (HF, not git)",
)

# Two phrasings, because the prompts use both and the first version of this file only
# read the first. Gate G3 executed the gap: mutating MEDIUM 30 -> 32 left this test
# GREEN while both prompts still said "12-30", so the docstring's "every compound it
# can find" found exactly one. A regex is a claim about coverage and has to be tested
# like one.
_LE_BOUND = re.compile(r"\b(SOFT|MEDIUM|HARD)\b[^.\n]*?<=\s*(\d+)")
_RANGE_BOUND = re.compile(r"\b(SOFT|MEDIUM|HARD)\b[^.\n]*?\b\d+\s*-\s*(\d+)\b")


def _stated_bounds(prompt: str) -> set[tuple[str, int]]:
    """Every (compound, upper bound) pair either phrasing states."""
    pairs = set()
    for pattern in (_LE_BOUND, _RANGE_BOUND):
        pairs |= {(m.group(1), int(m.group(2))) for m in pattern.finditer(prompt)}
    return pairs


def _orchestrator_prompt() -> str:
    from src.agents.strategy_orchestrator import RaceState, _build_orchestrator_prompt

    race_state = RaceState(
        driver="NOR",
        lap=30,
        total_laps=57,
        position=4,
        compound="MEDIUM",
        tyre_life=12,
        gap_ahead_s=2.0,
        pace_delta_s=0.0,
        risk_tolerance=0.5,
        air_temp=25.0,
        track_temp=35.0,
    )
    return _build_orchestrator_prompt(race_state, {}, "STAY_OUT")


def _prompts() -> dict[str, str]:
    """Both rendered prompts, so every check below covers the pair rather than one."""
    from src.agents.pit_strategy_agent import _PIT_STRATEGY_SYSTEM_PROMPT

    return {
        "pit agent prompt": _PIT_STRATEGY_SYSTEM_PROMPT,
        "orchestrator prompt": _orchestrator_prompt(),
    }


def test_no_prompt_states_a_capacity_the_table_disagrees_with():
    from src.agents.pit_strategy_agent import _STINT_CAPACITY_LAPS

    for name, prompt in _prompts().items():
        bounds = _stated_bounds(prompt)
        assert {"SOFT", "MEDIUM"} <= {compound for compound, _ in bounds}, name
        for compound, stated in bounds:
            expected = _STINT_CAPACITY_LAPS[compound]
            assert stated == expected, (
                f"{name} states {compound} <= {stated} but the selector uses {expected}"
            )


# The four guard-rail bounds, each of which was prose in both prompts while the
# deterministic rails computed against the constant. Gate G3 listed them; #741 had
# derived exactly one number and left these.
_MIN_STINT = re.compile(r"\b(SOFT|MEDIUM|HARD)\b[^.\n]*?>=\s*(\d+)\s*lap")
_BEFORE_LAP = re.compile(r"before lap (\d+)")
# Anchored on "when", because a looser pattern also matches the COMPOUND capacity line
# ("recommend only if remaining laps <= 18") and then asserts the guard-rail bound
# equals a stint capacity. Caught by this very test on its first run.
_LAST_LAPS = re.compile(r"when remaining laps <=\s*(\d+)")
_CLIFF_P10 = re.compile(r"cliff P10 <\s*(\d+)|laps_to_cliff P10 <\s*(\d+)")


def test_no_prompt_states_a_minimum_stint_the_rails_disagree_with():
    """`_MIN_STINT_LAPS` sat two sections above the one number #741 derived."""
    from src.strategy.inference.guard_rails import _MIN_STINT_LAPS

    for name, prompt in _prompts().items():
        stated = {m.group(1): int(m.group(2)) for m in _MIN_STINT.finditer(prompt)}
        assert stated, f"{name} states no minimum stint the pattern can see"
        for compound, value in stated.items():
            assert value == _MIN_STINT_LAPS[compound], (
                f"{name} says {compound} >= {value}, the rails enforce {_MIN_STINT_LAPS[compound]}"
            )


def test_no_prompt_states_a_pit_window_bound_the_rails_disagree_with():
    """The two hard bounds an LLM is told to treat as inviolable."""
    from src.strategy.inference.guard_rails import (
        _CLIFF_P10_SAFE,
        _NO_PIT_BEFORE_LAP,
        _NO_PIT_LAST_N_LAPS,
    )

    for name, prompt in _prompts().items():
        early = [int(m.group(1)) for m in _BEFORE_LAP.finditer(prompt)]
        late = [int(m.group(1)) for m in _LAST_LAPS.finditer(prompt)]
        cliff = [int(m.group(1) or m.group(2)) for m in _CLIFF_P10.finditer(prompt)]

        assert early, f"{name}: the early-window bound is no longer visible"
        assert late, f"{name}: the end-of-race bound is no longer visible"
        assert cliff, f"{name}: the cliff exception is no longer visible"

        assert set(early) == {_NO_PIT_BEFORE_LAP}, name
        assert set(late) == {_NO_PIT_LAST_N_LAPS}, name
        assert set(cliff) == {_CLIFF_P10_SAFE}, name


def test_the_undercut_threshold_is_not_restated_at_all():
    """This one cannot be interpolated, so it must not appear."""
    from src.agents.pit_strategy_agent import _PIT_STRATEGY_SYSTEM_PROMPT

    assert "0.522" not in _PIT_STRATEGY_SYSTEM_PROMPT
    assert "score_undercut_tool reports" in _PIT_STRATEGY_SYSTEM_PROMPT


# --- two rules, one number: the coupling #716 exposed ------------------------

_MEDIUM_BAND = re.compile(r"MEDIUM\b[^.\n]*?\b(\d+)\s*-\s*\d+")


def test_the_medium_suitability_floor_is_not_the_minimum_stint_bound():
    """Check the suitability floor against its own threshold."""
    from src.agents.pit_strategy_agent import _MEDIUM_SUITABILITY_FLOOR_LAPS
    from src.strategy.inference.guard_rails import _MIN_STINT_LAPS

    for name, prompt in _prompts().items():
        floors = {int(m.group(1)) for m in _MEDIUM_BAND.finditer(prompt)}
        assert floors, f"{name} states no MEDIUM band the pattern can see"
        assert floors == {_MEDIUM_SUITABILITY_FLOOR_LAPS}, (
            f"{name} states a MEDIUM suitability floor of {floors}, but the constant is "
            f"{_MEDIUM_SUITABILITY_FLOOR_LAPS}. If it now reads "
            f"{_MIN_STINT_LAPS['MEDIUM']}, the band has been re-coupled to the "
            f"minimum-stint bound and moves whenever that is recalibrated."
        )
