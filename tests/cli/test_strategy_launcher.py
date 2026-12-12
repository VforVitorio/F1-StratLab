"""Regression coverage for strategy launcher arguments."""

from pathlib import Path

import pytest

from scripts.cli.runner import build_sim_cmd


@pytest.mark.parametrize("rival", [None, "PIA"], ids=["single-driver", "head-to-head"])
def test_strategy_launcher_uses_2025_and_preserves_rival(rival: str | None) -> None:
    cmd = build_sim_cmd("Melbourne", "NOR", "McLaren", "1-1", "no-llm", rival=rival)

    assert Path(cmd[1]).name == "f1_sim.py"
    assert cmd[cmd.index("--year") + 1] == "2025"
    if rival is None:
        assert "--rival" not in cmd
    else:
        assert cmd[cmd.index("--rival") + 1] == rival
