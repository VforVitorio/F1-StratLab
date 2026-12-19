"""Verify the alternate CLI's run setup without loading models or using a provider."""

import io
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

import scripts.cli.setup_run as setup_run_module
from scripts.cli.setup_run import RunMode, prewarm_agents, quiet_startup, setup_run
from src.f1_strat_manager.provider import ProviderError

_PROVIDER = "F1_LLM_PROVIDER"


@pytest.mark.parametrize(
    ("flag", "environment", "dotenv_provider", "expected"),
    [
        ("lmstudio", "openai", "openai", "lmstudio"),
        ("openai", None, "lmstudio", "openai"),
        (None, "lmstudio", "openai", "lmstudio"),
        (None, None, "openai", "openai"),
    ],
)
def test_rich_provider_and_display(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    flag: str | None,
    environment: str | None,
    dotenv_provider: str | None,
    expected: str,
) -> None:
    monkeypatch.delenv(_PROVIDER, raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    if environment is not None:
        monkeypatch.setenv(_PROVIDER, environment)
    dotenv_path = tmp_path / ".env"
    if dotenv_provider is not None:
        dotenv_path.write_text(f"{_PROVIDER}={dotenv_provider}\n", encoding="utf-8")

    with setup_run(no_llm=False, provider=flag, dotenv_path=dotenv_path) as mode:
        assert mode.profile == "rich"
        assert mode.provider == expected
        assert mode.label == f"LLM · {expected}"
        assert os.environ[_PROVIDER] == expected

    assert os.environ.get(_PROVIDER) == environment


@pytest.mark.parametrize("setting", [None, "", "typo"])
def test_rich_requires_a_valid_provider(monkeypatch, tmp_path, setting):
    monkeypatch.delenv(_PROVIDER, raising=False)
    dotenv_path = tmp_path / ".env"
    if setting is not None:
        dotenv_path.write_text(f"{_PROVIDER}={setting}\n", encoding="utf-8")

    with pytest.raises(ProviderError, match=_PROVIDER):
        with setup_run(no_llm=False, dotenv_path=dotenv_path):
            pytest.fail("Entered a rich run without a valid provider")

    assert _PROVIDER not in os.environ


def _stub_module(monkeypatch: pytest.MonkeyPatch, name: str, **attributes: object) -> None:
    module = ModuleType(name)
    vars(module).update(attributes)
    monkeypatch.setitem(sys.modules, name, module)


@pytest.fixture
def warmups(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    class RadioConfig:
        @property
        def pipeline(self) -> None:
            calls.append("radio")

    _stub_module(monkeypatch, "src.agents.radio_agent", CFG=RadioConfig())
    _stub_module(
        monkeypatch, "src.agents.pace_agent", _get_default_pace_agent=lambda: calls.append("pace")
    )
    _stub_module(
        monkeypatch,
        "src.agents.race_situation_agent",
        _get_default_situation_agent=lambda: calls.append("situation"),
    )
    _stub_module(
        monkeypatch,
        "src.agents.pit_strategy_agent",
        _get_default_pit_agent=lambda: calls.append("pit"),
    )
    _stub_module(
        monkeypatch, "src.agents.tire_agent", _get_default_tire_agent=lambda: calls.append("tire")
    )
    return calls


def test_rich_prewarm_order(warmups: list[str], tmp_path: Path) -> None:
    with setup_run(no_llm=False, provider="lmstudio", dotenv_path=tmp_path / ".env") as mode:
        assert prewarm_agents(mode) is True

    assert warmups == ["pace", "radio", "situation", "pit", "tire"]


@pytest.mark.parametrize("environment", [None, "lmstudio"])
def test_offline_ignores_provider_and_creates_no_clients(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    warmups: list[str],
    environment: str | None,
) -> None:
    monkeypatch.delenv(_PROVIDER, raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    if environment is not None:
        monkeypatch.setenv(_PROVIDER, environment)
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(f"{_PROVIDER}=openai\n", encoding="utf-8")
    client_calls: list[str] = []

    def forbidden_client(*args: object, **kwargs: object) -> None:
        client_calls.append("client")
        raise AssertionError("Offline setup must not create an LLM client")

    _stub_module(monkeypatch, "langchain_openai", ChatOpenAI=forbidden_client)
    _stub_module(monkeypatch, "openai", OpenAI=forbidden_client, AsyncOpenAI=forbidden_client)
    with setup_run(no_llm=True, provider="openai", dotenv_path=dotenv_path) as mode:
        assert mode.provider is None
        assert mode.profile == "no-llm"
        assert mode.label == "no-LLM"
        assert os.environ.get(_PROVIDER) == environment
        assert prewarm_agents(mode) is True
        assert os.environ.get(_PROVIDER) == environment

    assert warmups == ["pace", "radio"]
    assert client_calls == []
    assert os.environ.get(_PROVIDER) == environment


def test_prewarm_failure_is_reported_without_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_mode: RunMode) -> None:
        raise RuntimeError("fixture failure")

    monkeypatch.setattr(setup_run_module, "_warm_agents", fail)

    assert prewarm_agents(RunMode(provider=None)) is False


def test_restores_terminal_and_startup_state_after_interrupt(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("TQDM_DISABLE", "0")
    monkeypatch.setenv(_PROVIDER, "lmstudio")
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    stderr = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)
    hook = threading.excepthook

    with pytest.raises(KeyboardInterrupt):
        with setup_run(no_llm=False, provider="openai", dotenv_path=tmp_path / ".env"):
            assert stdout.encoding == stderr.encoding == "utf-8"
            assert stdout.errors == stderr.errors == "replace"
            assert threading.excepthook is not hook
            with quiet_startup():
                assert os.environ["TQDM_DISABLE"] == "1"
                print("hidden Python output")
                os.write(1, b"hidden stdout")
                os.write(2, b"hidden stderr")
                raise KeyboardInterrupt

    assert threading.excepthook is hook
    assert sys.stdout is stdout and sys.stderr is stderr
    assert stdout.encoding == stderr.encoding == "cp1252"
    assert stdout.errors == stderr.errors == "strict"
    assert os.environ["TQDM_DISABLE"] == "0"
    assert os.environ[_PROVIDER] == "lmstudio"
    os.write(1, b"restored stdout")
    os.write(2, b"restored stderr")
    assert capfd.readouterr() == ("restored stdout", "restored stderr")


def test_thread_hook_only_filters_readerthread_decode_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forwarded: list[type[BaseException]] = []
    monkeypatch.setattr(threading, "excepthook", lambda args: forwarded.append(args.exc_type))

    def _readerthread(error: BaseException) -> None:
        raise error

    def dispatch(raise_error: Callable[[BaseException], None], error: BaseException) -> None:
        try:
            raise_error(error)
        except Exception as exc:
            args = threading.ExceptHookArgs(
                (type(exc), exc, exc.__traceback__, threading.current_thread())
            )
            threading.excepthook(args)

    def decode_error() -> UnicodeDecodeError:
        return UnicodeDecodeError("utf-8", b"\x82", 0, 1, "invalid start byte")

    def other_thread(error: BaseException) -> None:
        raise error

    with setup_run(no_llm=True):
        dispatch(_readerthread, decode_error())
        dispatch(other_thread, decode_error())
        dispatch(_readerthread, ValueError("unrelated failure"))

    assert forwarded == [UnicodeDecodeError, ValueError]
