"""Guard Arcade's launch configuration through the menu and direct viewer.

The parser, menu validation, replay constructor and strategy DTO run for real.
Only graphics, race preparation and process/network startup are replaced.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import dotenv.main
import pytest

arcade = pytest.importorskip("arcade", reason="the arcade replay is an optional surface")

from src.arcade import main as arcade_main  # noqa: E402
from src.arcade.app import F1ArcadeView  # noqa: E402
from src.arcade.data import SessionData  # noqa: E402
from src.arcade.strategy import SimConnector  # noqa: E402
from src.arcade.stream import TelemetryStreamServer  # noqa: E402
from src.arcade.views import MenuView  # noqa: E402
from src.f1_strat_manager.plan_selection import PlanSelection, require_plan_selection  # noqa: E402
from src.f1_strat_manager.provider import ProviderError  # noqa: E402


@pytest.fixture
def launch_window(monkeypatch):
    """Keep configuration real while isolating graphics and external work."""
    window = SimpleNamespace(width=1280, height=720, current_view=None)
    window.show_view = lambda view: setattr(window, "current_view", view)
    window.push_handlers = lambda **handlers: None
    monkeypatch.setattr(arcade, "Window", lambda *args, **kwargs: window)
    monkeypatch.setattr(arcade, "Text", lambda *args, **kwargs: SimpleNamespace())
    monkeypatch.setattr(arcade, "set_background_color", lambda color: None)
    monkeypatch.setattr(arcade, "run", lambda: None)
    session = SessionData(year=2025, location="Melbourne")
    monkeypatch.setattr("src.arcade.views.prepare_race", lambda *args, **kwargs: session)
    monkeypatch.setattr(SimConnector, "start", lambda self: None)
    monkeypatch.setattr(TelemetryStreamServer, "start", lambda self: None)
    monkeypatch.setattr(F1ArcadeView, "_spawn_pitwall", lambda self: None)
    return window


def _launch(monkeypatch, window, route: str, year: int, provider=None, *, no_llm=False):
    argv = ["f1-arcade"]
    if provider is not None:
        argv.extend(["--provider", provider])
    if route == "viewer":
        argv.extend(["--viewer", "--year", str(year), "--strategy"])
        if no_llm:
            argv.append("--no-llm")
    monkeypatch.setattr(sys, "argv", argv)
    arcade_main.main()
    menu = window.current_view
    if route == "menu":
        menu._cfg.year = year
        menu._cfg.strategy_mode = True
        menu._cfg.no_llm = no_llm
        menu.on_key_press(arcade.key.ENTER, 0)
    return menu


def _finish_launch(menu, window) -> F1ArcadeView:
    worker = menu._prep_thread
    assert worker is not None
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert menu._prep_error == ""
    menu.on_update(0.0)
    replay = window.current_view
    assert isinstance(replay, F1ArcadeView)
    return replay


def test_escape_stops_strategy_and_companion_before_closing(monkeypatch, launch_window):
    menu = _launch(monkeypatch, launch_window, "viewer", 2025, no_llm=True)
    replay = _finish_launch(menu, launch_window)
    stopped = []
    launch_window.remove_handlers = lambda **kwargs: None
    launch_window.close = lambda: stopped.append("window")
    replay._strategy_connector.stop = lambda: stopped.append("strategy")
    replay._stream_server.stop = lambda: stopped.append("stream")
    replay._pitwall_proc = SimpleNamespace(
        terminate=lambda: stopped.append("pitwall"), wait=lambda timeout: None
    )
    replay.on_key_press(arcade.key.ESCAPE, 0)
    assert stopped[-1] == "window"
    assert sorted(stopped[:-1]) == ["pitwall", "strategy", "stream"]


def test_slow_companion_is_reaped_after_kill():
    proc = Mock(spec=subprocess.Popen)
    proc.wait.side_effect = [subprocess.TimeoutExpired("pitwall", 3), 0]
    proc.poll.return_value = None
    assert F1ArcadeView._terminate(proc, "Pitwall") is None
    proc.kill.assert_called_once()
    assert proc.wait.call_count == 2


def test_failed_shutdown_keeps_the_handle_for_retry():
    proc = Mock(spec=subprocess.Popen)
    proc.terminate.side_effect = PermissionError()
    proc.poll.return_value = None
    proc.kill.side_effect = PermissionError()
    assert F1ArcadeView._terminate(proc, "Pitwall") is proc
    proc.terminate.side_effect = None
    proc.wait.return_value = 0
    assert F1ArcadeView._terminate(proc, "Pitwall") is None


@pytest.mark.parametrize(
    ("pyglet", "backend", "expected"),
    [
        (None, None, "openal,directsound,silent"),
        ("", None, "openal,directsound,silent"),
        (None, "", "openal,directsound,silent"),
        (" ", "openal, directsound, silent", "openal,directsound,silent"),
        (None, "silent", "silent"),
        ("openal", "silent", "openal"),
    ],
)
def test_windows_launcher_respects_explicit_audio_preferences(
    monkeypatch, launch_window, pyglet, backend, expected
):
    monkeypatch.setattr(arcade_main, "sys", SimpleNamespace(platform="win32"))
    for name, value in (("PYGLET_AUDIO", pyglet), ("ARCADE_SOUND_BACKENDS", backend)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    _launch(monkeypatch, launch_window, "menu", 2025, no_llm=True)
    assert os.environ["PYGLET_AUDIO"] == expected


@pytest.mark.parametrize("route", ["menu", "viewer"])
@pytest.mark.parametrize(
    ("explicit", "environment", "expected"),
    [
        ("openai", "lmstudio", "openai"),
        ("chatgpt", "openai", "chatgpt"),
        (None, "chatgpt", "chatgpt"),
        ("lmstudio", "openai", "lmstudio"),
        (None, "lmstudio", "lmstudio"),
        (None, "openai", "openai"),
        ("lmstudio", "invalid", "lmstudio"),
    ],
)
def test_provider_reaches_strategy_request(
    monkeypatch, launch_window, route, explicit, environment, expected
):
    """An explicit CLI provider wins; omission preserves the environment."""
    if expected == "chatgpt":
        monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "a" * 64)
        monkeypatch.setenv("F1_CHATGPT_MODEL", "fixture")
    if environment is None:
        monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("F1_LLM_PROVIDER", environment)
    menu = _launch(monkeypatch, launch_window, route, 2025, explicit)
    replay = _finish_launch(menu, launch_window)
    request = replay._strategy_connector._request
    assert request.provider == expected
    assert request.year == 2025
    assert request.no_llm is False
    assert os.getenv("F1_LLM_PROVIDER") == environment


@pytest.mark.parametrize("route", ["menu", "viewer"])
def test_chatgpt_selection_survives_account_change_during_preparation(
    monkeypatch, launch_window, route
):
    preparing = Event()
    resume = Event()

    def prepare(*args, **kwargs):
        preparing.set()
        assert resume.wait(timeout=5)
        return SessionData(year=2025, location="Melbourne")

    def select(account, effort, orchestrator_effort):
        monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", account * 64)
        monkeypatch.setenv("F1_CHATGPT_MODEL", f"specialist-{account}")
        monkeypatch.setenv("F1_CHATGPT_EFFORT", effort)
        monkeypatch.setenv("F1_CHATGPT_ORCHESTRATOR_MODEL", f"orchestrator-{account}")
        monkeypatch.setenv("F1_CHATGPT_ORCHESTRATOR_EFFORT", orchestrator_effort)

    monkeypatch.setattr("src.arcade.views.prepare_race", prepare)
    select("a", "low", "high")
    menu = _launch(monkeypatch, launch_window, route, 2025, "chatgpt")
    try:
        assert preparing.wait(timeout=5)
        select("b", "medium", "xhigh")
    finally:
        resume.set()

    connector = _finish_launch(menu, launch_window)._strategy_connector
    observed = []
    monkeypatch.setattr(
        connector, "_drive_pipeline", lambda: observed.append(require_plan_selection())
    )
    Thread.start(connector)
    connector.join(timeout=5)
    assert not connector.is_alive()
    assert observed == [PlanSelection("a" * 64, "specialist-a", "low", "orchestrator-a", "high")]
    assert require_plan_selection().connection_id == "b" * 64
    with pytest.raises(ProviderError, match="before launch"):
        SimConnector(connector._request, connector._state)


@pytest.mark.parametrize("route", ["menu", "viewer"])
def test_no_llm_ignores_invalid_provider(monkeypatch, launch_window, route):
    monkeypatch.setenv("F1_LLM_PROVIDER", "invalid")
    menu = _launch(monkeypatch, launch_window, route, 2025, "invalid", no_llm=True)
    replay = _finish_launch(menu, launch_window)
    request = replay._strategy_connector._request
    assert request.provider is None
    assert request.no_llm is True
    assert os.getenv("F1_LLM_PROVIDER") == "invalid"


def test_dotenv_provider_survives_a_viewer_override(monkeypatch, launch_window, tmp_path):
    env_file = tmp_path / ".env"
    original = "F1_LLM_PROVIDER=lmstudio\n"
    env_file.write_text(original, encoding="utf-8")
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(dotenv.main, "find_dotenv", lambda: str(env_file))
    importlib.reload(arcade_main)

    menu = _launch(monkeypatch, launch_window, "viewer", 2025, "openai")
    replay = _finish_launch(menu, launch_window)
    assert replay._strategy_connector._request.provider == "openai"
    assert env_file.read_text(encoding="utf-8") == original
    assert os.getenv("F1_LLM_PROVIDER") == "lmstudio"

    menu = _launch(monkeypatch, launch_window, "viewer", 2025)
    replay = _finish_launch(menu, launch_window)
    assert replay._strategy_connector._request.provider == "lmstudio"


@pytest.mark.parametrize("environment", [None, "", "invalid"])
def test_menu_requires_a_choice_before_preparation(monkeypatch, launch_window, environment):
    if environment is None:
        monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("F1_LLM_PROVIDER", environment)
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-key")

    menu = _launch(monkeypatch, launch_window, "menu", 2025)
    assert menu._prep_thread is None
    assert "Choose LM Studio" in menu._error
    field = menu._fields[menu._focus_idx]
    assert field.key == "provider"
    assert field.get_value(menu._cfg) == "Choose with LEFT/RIGHT"

    menu.on_key_press(arcade.key.LEFT, 0)
    menu.on_key_press(arcade.key.ENTER, 0)
    replay = _finish_launch(menu, launch_window)
    assert replay._strategy_connector._request.provider == "lmstudio"
    assert os.getenv("F1_LLM_PROVIDER") == environment


@pytest.mark.parametrize("environment", [None, "", "invalid"])
def test_noninteractive_viewer_fails_before_creating_a_window(
    monkeypatch, launch_window, environment
):
    if environment is None:
        monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("F1_LLM_PROVIDER", environment)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))

    with pytest.raises(SystemExit, match="--provider lmstudio"):
        _launch(monkeypatch, launch_window, "viewer", 2025)
    assert launch_window.current_view is None


def test_interactive_viewer_retries_invalid_choice(monkeypatch, launch_window):
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    answers = iter(["invalid", "OpenAI"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    menu = _launch(monkeypatch, launch_window, "viewer", 2025)
    replay = _finish_launch(menu, launch_window)
    assert replay._strategy_connector._request.provider == "openai"
    assert "F1_LLM_PROVIDER" not in os.environ


def test_interactive_viewer_can_cancel_before_creating_a_window(monkeypatch, launch_window):
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt: "")

    with pytest.raises(SystemExit, match="cancelled"):
        _launch(monkeypatch, launch_window, "viewer", 2025)
    assert launch_window.current_view is None


def test_programmatic_replay_rejects_missing_provider(monkeypatch, launch_window):
    monkeypatch.delenv("F1_LLM_PROVIDER", raising=False)
    replay = object.__new__(F1ArcadeView)
    replay._provider = None
    replay._no_llm = False
    replay._session = SessionData(year=2025, location="Melbourne")

    with pytest.raises(ProviderError, match="F1_LLM_PROVIDER"):
        replay._init_strategy_layer()


@pytest.mark.parametrize("route", ["menu", "viewer"])
@pytest.mark.parametrize("year", [2023, 2024])
def test_strategy_year_is_rejected_before_preparation(monkeypatch, launch_window, route, year):
    """Both entry paths stop before creating a preparation worker."""
    menu = _launch(monkeypatch, launch_window, route, year)

    assert isinstance(menu, MenuView)
    assert menu._error == "strategy requires year 2025"
    assert menu._loading is False
    assert menu._prep_thread is None
    assert menu._prep_result is None
    assert launch_window.current_view is menu
