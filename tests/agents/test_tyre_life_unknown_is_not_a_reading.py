"""Preserve missing tyre age through N15 and N06 and report the value served."""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.agents.pace_agent import _previous_tyre_life, _unknown_if_missing
from src.agents.pit_strategy_agent import _MAX_TRAINED_TYRE_LIFE, PitStrategyAgent
from src.agents.race_state_builder import UNKNOWN_TYRE_LIFE

read = PitStrategyAgent._tyre_life_in

# Every way an age can be absent. The middle one is the original trap: a Series
# `.get` returns the STORED NaN, so a default in the call never fires.
ABSENT = {
    "a NaN value in a present column": pd.Series({"TyreLife": np.nan}),
    "the column missing entirely": pd.Series({"Driver": "NOR"}),
    "an explicit None": pd.Series({"TyreLife": None}, dtype=object),
}


@pytest.mark.parametrize("shape", sorted(ABSENT))
def test_an_absent_age_is_the_non_colliding_unknown(shape: str) -> None:
    served = read(ABSENT[shape])
    assert served == UNKNOWN_TYRE_LIFE
    assert served != 1


def test_a_real_fresh_set_is_untouched() -> None:
    """The other half of a sentinel: it must not eat a legitimate reading."""
    assert read(pd.Series({"TyreLife": 1.0})) == 1


@pytest.mark.parametrize(
    ("stored", "served"),
    [(2.0, 2), (17.0, 17), (49.0, 49), (50.0, 50), (51.0, 50), (63.0, 50), (200.0, 50)],
)
def test_a_present_age_is_passed_through_and_clipped_at_the_ceiling(
    stored: float, served: int
) -> None:
    assert read(pd.Series({"TyreLife": stored})) == served


def test_the_warning_reports_what_is_served_not_the_ceiling(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Check the warning above the ceiling and below the trained floor."""
    with caplog.at_level(logging.WARNING):
        read(pd.Series({"TyreLife": float(_MAX_TRAINED_TYRE_LIFE + 13)}))
    assert "outside its trained range" in caplog.text
    assert f"served {_MAX_TRAINED_TYRE_LIFE}" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        read(pd.Series({"TyreLife": np.nan}))
    assert "outside its trained range" in caplog.text
    assert "TyreLife missing" in caplog.text
    assert f"served {UNKNOWN_TYRE_LIFE}" in caplog.text
    assert f"served {_MAX_TRAINED_TYRE_LIFE}" not in caplog.text


def test_the_constant_is_shared_rather_than_retyped() -> None:
    """The two cannot drift apart again if there is only one of them."""
    import src.agents.pit_strategy_agent as module

    assert module.UNKNOWN_TYRE_LIFE is UNKNOWN_TYRE_LIFE


PACE_SOURCE = Path(__file__).resolve().parents[2] / "src" / "agents" / "pace_agent.py"


def test_the_published_unknown_survives_the_hop_to_n06() -> None:
    """A stored 0 must arrive as 0, which is what `or` could not do."""
    assert _unknown_if_missing(UNKNOWN_TYRE_LIFE) == UNKNOWN_TYRE_LIFE


def test_a_missing_age_is_the_same_unknown_for_both_models() -> None:
    """One constant, so N06 and N15 cannot drift the way N15 and the builder did."""
    assert _unknown_if_missing(None) == read(pd.Series({"TyreLife": np.nan}))


def test_n06_still_sees_a_real_fresh_set() -> None:
    assert _unknown_if_missing(1) == 1
    assert _unknown_if_missing(17) == 17


def test_an_unknown_produces_no_previous_age() -> None:
    """`_previous_tyre_life` returns None at <= 1, so the unknown reaches the
    booster as NaN rather than as a fabricated lap count."""
    assert _previous_tyre_life(_unknown_if_missing(0)) is None
    assert _previous_tyre_life(_unknown_if_missing(17)) == 16


def test_run_from_state_does_not_or_the_tyre_age() -> None:
    """Reject a truthiness fallback that overwrites the published zero sentinel."""
    tree = ast.parse(PACE_SOURCE.read_text(encoding="utf-8"))
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "run_from_state":
            continue
        for op in ast.walk(node):
            if not isinstance(op, ast.BoolOp) or not isinstance(op.op, ast.Or):
                continue
            for value in op.values:
                names = {
                    arg.value
                    for call in ast.walk(value)
                    if isinstance(call, ast.Call)
                    for arg in call.args
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                }
                if "tyre_life" in names:
                    offenders.append(op.lineno)
    assert not offenders, (
        f"run_from_state ORs a tyre age at line(s) {sorted(set(offenders))}; `or` is "
        "false for 0, which is the published unknown, so it becomes a fresh set"
    )
