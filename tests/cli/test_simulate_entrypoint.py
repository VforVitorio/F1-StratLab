"""Verify the opt-in module entrypoint reuses the public preflight."""

from __future__ import annotations

import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

from scripts import f1_sim
from scripts.cli import simulate

ROOT = Path(__file__).resolve().parents[2]


def test_main_uses_shared_preflight_then_runs_candidate(monkeypatch):
    args = Namespace(lap_range=(5, 7))
    calls = []

    def preflight(*, prog, interactive):
        calls.append(("preflight", prog, interactive))
        return args

    def run_cli(parsed):
        calls.append(("candidate", parsed))
        return 0

    monkeypatch.setattr(f1_sim, "parse_and_validate", preflight)
    monkeypatch.setattr(simulate, "run_cli", run_cli)

    simulate.main()

    assert calls == [
        ("preflight", "python -m scripts.cli.simulate", True),
        ("candidate", args),
    ]


def test_main_propagates_interrupt_exit_status(monkeypatch):
    monkeypatch.setattr(f1_sim, "parse_and_validate", lambda **_kwargs: Namespace(lap_range=None))
    monkeypatch.setattr(simulate, "run_cli", lambda _args: 130)

    with pytest.raises(SystemExit) as exc:
        simulate.main()

    assert exc.value.code == 130


@pytest.mark.parametrize(
    ("arguments", "status", "expected"),
    [
        (["--help"], 0, "--no-llm"),
        (["--version"], 0, "python -m scripts.cli.simulate"),
        (["Melbourne", "NOR", "McLaren", "--year", "2024"], 2, "unsupported season 2024"),
    ],
)
def test_module_cli_exits_before_simulation_imports(arguments, status, expected):
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-m", "scripts.cli.simulate", *arguments],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )

    assert result.returncode == status
    output = result.stdout + result.stderr
    assert expected in output
    assert "Traceback" not in output
