"""Check shared inference keywords and PIT EXIT wiring at both call sites."""

from __future__ import annotations

import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS
from tests.engine.ast_helpers import kwargs_passed_by

pytestmark = pytest.mark.skipif(
    not _HAS_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)


_THREADED_CALLEES = ("_assemble_recommendation", "_build_orchestrator_prompt")


@pytest.mark.parametrize("callee", _THREADED_CALLEES)
def test_the_engine_threads_every_argument_the_orchestrator_does(callee: str):
    """Replay must forward all stateless orchestrator keywords. Replay-only memory is checked separately."""
    import src.agents.strategy_orchestrator as orch
    from src.strategy.inference import engine

    engine_kwargs = kwargs_passed_by(engine._run_rich, callee)
    orch_kwargs = kwargs_passed_by(orch.run_strategy_orchestrator_from_state, callee)

    assert orch_kwargs, f"no call to {callee} found in run_strategy_orchestrator_from_state"
    if callee == "_assemble_recommendation":
        assert "live_drivers" in orch_kwargs, "the orchestrator dropped the live drivers guard"
        assert "live_drivers" in engine_kwargs, "the rich engine dropped the live drivers guard"

    missing = orch_kwargs - engine_kwargs
    assert not missing, (
        f"the engine's rich profile does not thread {sorted(missing)} into "
        f"{callee}, so whatever those arguments guard is dead on every "
        f"surface that uses the default profile"
    )


def test_both_profiles_open_the_draw_capture_and_forward_the_rejoin():
    from src.strategy.inference import engine, no_llm

    for name, func in (("rich", engine._run_rich), ("no_llm", no_llm.run_no_llm_lap)):
        mc_kwargs = kwargs_passed_by(func, "_run_mc_simulation")
        assert mc_kwargs, f"{name} no longer calls _run_mc_simulation; this guard is dead"
        assert "capture" in mc_kwargs, (
            f"the {name} profile scores the candidates without opening the draw "
            f"capture, so the rejoin readout has nothing to price the stop with"
        )

        outputs_kwargs = kwargs_passed_by(func, "_assemble_agent_outputs")
        assert outputs_kwargs, f"{name} no longer calls _assemble_agent_outputs"
        assert "rejoin" in outputs_kwargs, (
            f"the {name} profile captured the draws and then dropped the readout "
            f"on the floor before the surfaces could see it"
        )
