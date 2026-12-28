"""Keep the N15 warning bound tied to its feature clip."""

from __future__ import annotations

import logging


def _tyre_life_in(value):
    """Call the real feature builder with a one-field pandas row."""
    import pandas as pd

    from src.agents.pit_strategy_agent import PitStrategyAgent

    return PitStrategyAgent._tyre_life_in(pd.Series({"TyreLife": value}))


def test_an_in_range_call_says_nothing(caplog):
    """A normal stint must not produce a warning, or the signal is worthless."""
    with caplog.at_level(logging.WARNING):
        _tyre_life_in(20)

    assert not [r for r in caplog.records if "trained range" in r.message]


def test_the_envelope_bound_is_the_clip_constant_not_a_second_number():
    """One source for the ceiling. A retyped boundary has shipped wrong here before."""
    from src.agents.pit_strategy_agent import _MAX_TRAINED_TYRE_LIFE, _N15_TYRE_LIFE_ENVELOPE

    _lower, upper = _N15_TYRE_LIFE_ENVELOPE.bounds["tyre_life_in"]
    assert upper == float(_MAX_TRAINED_TYRE_LIFE)
