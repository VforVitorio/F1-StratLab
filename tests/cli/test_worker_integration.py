"""Verify the interactive handlers preflight and report worker results honestly."""

from __future__ import annotations

import sys
import time
from argparse import Namespace
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from scripts.cli import runner
from scripts.cli.run_result import RunResult


class _Worker:
    def __init__(self, result: RunResult) -> None:
        self.result = result
        self.calls: list[tuple[Namespace, list[str], str, int]] = []

    def run(
        self, args: Namespace, fallback_cmd: list[str], *, request_id: str, t0_ns: int
    ) -> RunResult:
        self.calls.append((args, fallback_cmd, request_id, t0_ns))
        return self.result


def _result(
    *,
    counts: dict[str, int] | None = None,
    used_fallback: bool = False,
    fallback_started: bool = False,
    process_status: int = 0,
    error_type: str | None = None,
) -> RunResult:
    return RunResult(
        request_id="request-1",
        process_status=process_status,
        provider="openai",
        lap_status_counts=counts,
        prewarm_succeeded=None if used_fallback else True,
        worker_healthy=None if used_fallback else True,
        t0_ns=100,
        t1_ns=None,
        t2_ns=None,
        worker_pid=None if used_fallback else 4321,
        used_fallback=used_fallback,
        error_type=error_type,
        fallback_started=fallback_started,
    )


def _configure_menu(monkeypatch, *, output: StringIO, provider: str = "openai") -> None:
    monkeypatch.setattr(runner, "console", Console(file=output, width=120, force_terminal=False))
    monkeypatch.setattr(runner, "_pick_prepared_race", lambda _races: Path("raw/2025/Melbourne"))
    monkeypatch.setattr(runner, "pick_driver", lambda *_args, **_kwargs: ("NOR", "McLaren"))
    monkeypatch.setattr(
        runner,
        "_load_driver_data",
        lambda *_args, **_kwargs: {"NOR": ("McLaren", frozenset({5, 6}))},
    )
    monkeypatch.setattr(runner, "pick_laps", lambda *_args: "5-6")
    monkeypatch.setattr(runner, "pick_provider", lambda _dotenv_path: provider)
    monkeypatch.setattr(time, "perf_counter_ns", lambda: 100)


@pytest.mark.parametrize(
    ("provider", "rival"),
    [("openai", None), ("no-llm", None), ("no-llm", "VER")],
    ids=["rich-single", "offline-single", "offline-h2h"],
)
def test_menu_preflights_exact_fallback_command_before_dispatch(
    monkeypatch, tmp_path: Path, provider: str, rival: str | None
) -> None:
    output = StringIO()
    worker = _Worker(_result(counts={"OK": 2, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0}))
    _configure_menu(monkeypatch, output=output, provider=provider)
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_args, **_kwargs: rival)
    monkeypatch.setattr(
        runner, "run_subprocess", lambda *_args: pytest.fail("valid run bypassed the worker")
    )
    no_llm = provider == "no-llm"
    validated = Namespace(
        no_llm=no_llm,
        provider=None if no_llm else provider,
        gp_name="Melbourne",
        driver="NOR",
        rival=rival,
    )
    calls = []

    def preflight(argv: list[str], *, prog: str) -> Namespace:
        calls.append((argv, prog))
        return validated

    monkeypatch.setattr("scripts.f1_sim.parse_and_validate", preflight)

    script_dir = tmp_path / "scripts"
    launch = runner.run_h2h if rival else runner.run_single
    launch(["Melbourne"], tmp_path, script_dir, worker)

    expected = [sys.executable, str(script_dir / "f1_sim.py"), "Melbourne", "NOR", "McLaren"]
    expected.extend(["--year", "2025"])
    expected.extend(["--no-llm"] if no_llm else ["--provider", "openai"])
    expected.extend(["--laps", "5-6"])
    if rival:
        expected.extend(["--rival", rival])
    expected.extend(["--raw-dir", str(Path("raw/2025")), "--no-first-run"])
    assert calls == [(expected[2:], "f1-strat")]
    [(args, fallback_cmd, request_id, t0_ns)] = worker.calls
    assert args is validated
    assert fallback_cmd == expected
    assert request_id and t0_ns == 100


def test_invalid_preflight_never_dispatches_worker(monkeypatch, tmp_path: Path) -> None:
    output = StringIO()
    worker = _Worker(_result())
    _configure_menu(monkeypatch, output=output)

    def reject(*_args, **_kwargs):
        raise SystemExit(2)

    monkeypatch.setattr("scripts.f1_sim.parse_and_validate", reject)

    runner.run_single(["Melbourne"], tmp_path, tmp_path / "scripts", worker)

    assert worker.calls == []


def test_status_zero_with_lap_errors_is_not_reported_as_clean(monkeypatch, tmp_path: Path) -> None:
    output = StringIO()
    worker = _Worker(
        _result(counts={"OK": 1, "ERROR": 1, "DNF": 0, "INCOMPLETE": 0}, process_status=0)
    )
    _configure_menu(monkeypatch, output=output)
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_args, **_kwargs: "VER")
    monkeypatch.setattr(
        "scripts.f1_sim.parse_and_validate",
        lambda *_args, **_kwargs: Namespace(
            no_llm=False, provider="openai", gp_name="Melbourne", driver="NOR", rival="VER"
        ),
    )

    runner.run_h2h(["Melbourne"], tmp_path, tmp_path / "scripts", worker)

    text = output.getvalue()
    assert "completed with errors" in text.lower()
    assert "1 error" in text.lower()
    assert "completed successfully" not in text.lower()


def test_fallback_exit_zero_is_not_reported_as_clean(monkeypatch, tmp_path: Path) -> None:
    output = StringIO()
    worker = _Worker(_result(used_fallback=True, fallback_started=True, process_status=0))
    _configure_menu(monkeypatch, output=output)
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_args, **_kwargs: "VER")
    monkeypatch.setattr(
        "scripts.f1_sim.parse_and_validate",
        lambda *_args, **_kwargs: Namespace(
            no_llm=False, provider="openai", gp_name="Melbourne", driver="NOR", rival="VER"
        ),
    )

    runner.run_h2h(["Melbourne"], tmp_path, tmp_path / "scripts", worker)

    text = output.getvalue().lower()
    assert "fallback" in text
    assert "lap-level status" in text
    assert "completed successfully" not in text


def test_fallback_launch_failure_reports_no_run(monkeypatch, tmp_path: Path) -> None:
    output = StringIO()
    worker = _Worker(_result(used_fallback=True, process_status=1))
    _configure_menu(monkeypatch, output=output)
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_args, **_kwargs: "VER")
    monkeypatch.setattr(
        "scripts.f1_sim.parse_and_validate",
        lambda *_args, **_kwargs: Namespace(
            no_llm=False, provider="openai", gp_name="Melbourne", driver="NOR", rival="VER"
        ),
    )

    runner.run_h2h(["Melbourne"], tmp_path, tmp_path / "scripts", worker)

    text = output.getvalue().lower()
    assert "fallback could not start" in text
    assert "no simulation ran" in text
    assert "fallback exited" not in text
    assert "completed successfully" not in text


def test_worker_exception_preserves_partial_result_diagnostic(monkeypatch, tmp_path: Path) -> None:
    output = StringIO()
    worker = _Worker(
        _result(
            counts={"OK": 1, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0},
            process_status=1,
            error_type="RuntimeError",
        )
    )
    _configure_menu(monkeypatch, output=output)
    monkeypatch.setattr(
        "scripts.f1_sim.parse_and_validate",
        lambda *_args, **_kwargs: Namespace(
            no_llm=False, provider="openai", gp_name="Melbourne", driver="NOR"
        ),
    )

    runner.run_single(["Melbourne"], tmp_path, tmp_path / "scripts", worker)

    text = output.getvalue().lower()
    assert "run stopped with runtimeerror" in text
    assert "completed successfully" not in text


def test_quitting_initial_menu_does_not_prepare_data_or_start_a_worker(
    monkeypatch, tmp_path
) -> None:
    import multiprocessing.process

    import scripts.f1_cli as f1_cli
    from src.f1_strat_manager import data_cache

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(data_cache, "_snapshot_download", lambda *_a, **_k: pytest.fail("download"))
    monkeypatch.setattr(f1_cli, "console", Console(file=StringIO(), force_terminal=False))
    monkeypatch.setattr(f1_cli, "make_banner", lambda: "banner")
    monkeypatch.setattr(f1_cli, "pick_mode", lambda: "quit")
    monkeypatch.setattr(
        multiprocessing.process.BaseProcess,
        "start",
        lambda *_args, **_kwargs: pytest.fail("quit started a worker process"),
    )

    f1_cli._run_wizard()

    assert not list(tmp_path.iterdir())
