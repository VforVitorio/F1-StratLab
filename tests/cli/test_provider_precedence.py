"""Exercise provider choice, persistence, and Compose handoff offline."""

import os
import sys

import pytest

from scripts import run_webapp
from scripts.cli import pickers


@pytest.fixture(autouse=True)
def unset_provider(monkeypatch):
    monkeypatch.setenv("F1_LLM_PROVIDER", "lmstudio")
    monkeypatch.delenv("F1_LLM_PROVIDER")
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)


@pytest.mark.parametrize("save", [False, True])
def test_picker_saves_only_with_explicit_confirmation(monkeypatch, tmp_path, save):
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("# local settings\nF1_MCP_ENABLED=false", encoding="utf-8")
    monkeypatch.setattr(pickers, "_arrow_pick", lambda *args, **kwargs: 2)

    def confirm(message, *, default):
        assert "lmstudio" in message and ".env" in message
        assert default is False
        return save

    monkeypatch.setattr(pickers.Confirm, "ask", confirm)

    assert pickers.pick_provider(dotenv_path) == "lmstudio"
    expected = "# local settings\nF1_MCP_ENABLED=false"
    if save:
        expected += "\nF1_LLM_PROVIDER=lmstudio\n"
    assert dotenv_path.read_text(encoding="utf-8") == expected
    assert os.getenv("F1_LLM_PROVIDER") == ("lmstudio" if save else None)


@pytest.mark.parametrize("setting", ["", "typo", "openai"])
def test_picker_keeps_existing_dotenv_assignment(monkeypatch, tmp_path, setting):
    dotenv_path = tmp_path / ".env"
    original = f"F1_LLM_PROVIDER={setting}\n"
    dotenv_path.write_text(original, encoding="utf-8")
    monkeypatch.setenv("F1_LLM_PROVIDER", setting)

    def choose(_title, options, *, default):
        assert default == (1 if setting == "openai" else 0)
        assert "LM Studio" in options[2]
        return 2

    monkeypatch.setattr(pickers, "_arrow_pick", choose)
    monkeypatch.setattr(pickers.Confirm, "ask", lambda *a, **kw: pytest.fail("Unexpected save"))

    assert pickers.pick_provider(dotenv_path) == "lmstudio"
    assert dotenv_path.read_text(encoding="utf-8") == original
    assert os.getenv("F1_LLM_PROVIDER") == setting


@pytest.fixture
def webapp(monkeypatch, tmp_path):
    calls = []

    def compose(command, *, cwd, env):
        calls.append((command, cwd, env.get("F1_LLM_PROVIDER")))
        return 7

    monkeypatch.setattr(run_webapp, "__file__", str(tmp_path / "scripts" / "run_webapp.py"))
    monkeypatch.setattr(run_webapp.shutil, "which", lambda _name: "docker")
    monkeypatch.setattr(run_webapp.subprocess, "call", compose)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    (tmp_path / "docker-compose.yml").touch()
    return calls


def test_strategy_picker_offers_plan_without_saving_it(monkeypatch, tmp_path):
    def choose(_title, options, *, default):
        assert default == 0
        assert any("ChatGPT" in option for option in options)
        return 3

    monkeypatch.setattr(pickers, "_arrow_pick", choose)
    monkeypatch.setattr(pickers.Confirm, "ask", lambda *a, **kw: pytest.fail("Unexpected save"))
    dotenv_path = tmp_path / ".env"

    assert pickers.pick_provider(dotenv_path) == "chatgpt"
    assert not dotenv_path.exists()


@pytest.mark.parametrize(
    ("config", "flags", "selected"),
    [
        (None, [], None),
        ("openai", [], "openai"),
        ("openai", ["--provider=lmstudio"], "lmstudio"),
        ("openai", ["--provider", "typo", "--no-llm"], ""),
    ],
)
def test_webapp_headless_hands_provider_to_compose(
    monkeypatch, tmp_path, capsys, webapp, config, flags, selected
):
    if config is not None:
        (tmp_path / ".env").write_text(f"F1_LLM_PROVIDER={config}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["f1-webapp", *flags, "--build", "-d"])
    monkeypatch.setattr(pickers, "_arrow_pick", lambda *a, **kw: pytest.fail("Unexpected prompt"))

    assert run_webapp.main() == 7
    assert webapp == [(["docker", "compose", "up", "--build", "-d"], tmp_path, selected)]
    if config is None:
        assert "F1_LLM_PROVIDER" in capsys.readouterr().err
        assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize(("choice", "selected"), [(0, ""), (2, "lmstudio")])
def test_webapp_prompts_for_provider_or_browsing(monkeypatch, tmp_path, webapp, choice, selected):
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "-d"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    def pick(_title, options, *, default):
        assert default == 0
        assert options[0] == "Browse data with inference disabled"
        assert "ChatGPT" in options[3]
        return choice

    monkeypatch.setattr(pickers, "_arrow_pick", pick)
    monkeypatch.setattr(pickers.Confirm, "ask", lambda *a, **kw: False)

    assert run_webapp.main() == 7
    assert webapp == [(["docker", "compose", "up", "-d"], tmp_path, selected)]
    assert not (tmp_path / ".env").exists()


def test_webapp_no_llm_masks_legacy_chat_and_preserves_dotenv(monkeypatch, tmp_path, webapp):
    dotenv_path = tmp_path / ".env"
    original = b"F1_LLM_PROVIDER=openai\r\nLLM_PROVIDER=lmstudio\r\n"
    dotenv_path.write_bytes(original)
    monkeypatch.setenv("LLM_PROVIDER", "lmstudio")
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "--no-llm"])
    monkeypatch.setattr(pickers, "_arrow_pick", lambda *a, **kw: pytest.fail("Unexpected prompt"))

    assert run_webapp.main() == 7
    assert webapp == [(["docker", "compose", "up"], tmp_path, "")]
    assert dotenv_path.read_bytes() == original
    assert "F1_LLM_PROVIDER" not in os.environ


def test_webapp_rejects_invalid_flag_before_compose(monkeypatch, capsys, webapp):
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "--provider", "typo"])

    with pytest.raises(SystemExit) as exc:
        run_webapp.main()

    assert exc.value.code == 2
    assert "--provider openai" in capsys.readouterr().err
    assert not webapp


def test_webapp_help_does_not_require_docker_or_compose(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "--help"])
    monkeypatch.setattr(run_webapp.shutil, "which", lambda *_: pytest.fail("Looked for Docker"))

    assert run_webapp.main() == 0
    assert "--no-llm" in capsys.readouterr().out


def test_concurrent_save_leaves_the_other_launchers_lock_and_settings_intact(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# existing settings")
    lock = tmp_path / ".env.provider.lock"
    lock.touch()
    monkeypatch.setattr(pickers.Confirm, "ask", lambda *a, **kw: True)
    pickers._offer_provider_save(path, "openai")
    assert path.read_text() == "# existing settings"
    assert lock.exists()
    assert "F1_LLM_PROVIDER" not in os.environ


def test_webapp_cannot_reuse_a_container_with_the_previous_provider(monkeypatch, webapp):
    monkeypatch.setattr(sys, "argv", ["f1-webapp", "--no-llm", "--no-recreate"])
    with pytest.raises(SystemExit) as exc:
        run_webapp.main()
    assert exc.value.code == 2
    assert not webapp
