"""Keep per-race decision history out of stateless recommendation requests."""

from __future__ import annotations

import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS
from tests.engine.ast_helpers import kwargs_passed_by

pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)

_PROMPT_BUILDER = "_build_orchestrator_prompt"
_MEMORY_ARG = "memory_block"


def test_the_stateless_entry_point_does_not_pass_a_memory_block():
    import src.agents.strategy_orchestrator as orch

    passed = kwargs_passed_by(orch.run_strategy_orchestrator_from_state, _PROMPT_BUILDER)

    assert passed, (
        f"no call to {_PROMPT_BUILDER} found in run_strategy_orchestrator_from_state; "
        f"this guard is inspecting a call site that no longer exists"
    )
    assert _MEMORY_ARG not in passed, (
        f"run_strategy_orchestrator_from_state now passes {_MEMORY_ARG!r}, but it is the "
        f"entry point for /recommend and the MCP tool, which are stateless per request "
        f"and have no race-scoped object to accumulate one on. Whatever it is passing "
        f"is not this race's history. See src/strategy/inference/decision_memory.py."
    )


def test_the_prompt_builder_still_accepts_a_memory_block():
    import inspect

    import src.agents.strategy_orchestrator as orch

    signature = inspect.signature(orch._build_orchestrator_prompt)

    assert _MEMORY_ARG in signature.parameters
    assert signature.parameters[_MEMORY_ARG].default == "", (
        "the memory block must default to empty: the stateless surfaces call the "
        "builder without it and have to keep the prompt they had"
    )
