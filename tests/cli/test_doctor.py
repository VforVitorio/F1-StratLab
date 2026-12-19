"""Exercise the launcher diagnostic without a wizard or network access."""

import os
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.cli import doctor


@pytest.fixture
def ready_data(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    for relative in (*doctor._REQUIRED_ASSETS, "raw/2025/Melbourne/laps.parquet"):
        asset = data / relative
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"fixture")
    (data / "raw/2025/Melbourne/metadata.json").write_text('{"year": 2025}', encoding="utf-8")
    return data


@pytest.fixture
def cpu_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "F1_LLM_PROVIDER",
        "OPENAI_API_KEY",
        "F1_STRAT_DATA_ROOT",
        "PYTHON_DOTENV_DISABLED",
        "DOCTOR_TEST_DATA",
    ):
        monkeypatch.delenv(name, raising=False)

    def cpu_probe(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=b"0\n")

    monkeypatch.setattr(doctor.subprocess, "run", cpu_probe)


def test_doctor_reports_missing_dependencies_without_importing_the_wizard(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    data = tmp_path / "missing-data"
    env.update(F1_STRAT_DATA_ROOT=str(data), F1_LLM_PROVIDER="", PYTHON_DOTENV_DISABLED="1")

    completed = subprocess.run(
        [sys.executable, "-IBS", str(root / "scripts" / "f1_cli.py"), "--doctor"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 1
    assert completed.stderr == ""
    assert "[FAIL] Dependencies" in completed.stdout
    assert "rich" in completed.stdout
    assert "uv sync" in completed.stdout
    assert "[FAIL] Data" in completed.stdout
    assert not data.exists()


def test_installed_tool_under_repo_is_ready_without_provider(
    tmp_path: Path,
    ready_data: Path,
    cpu_environment: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (tmp_path / ".env").write_text("F1_LLM_PROVIDER=openai\n", encoding="utf-8")
    tool = tmp_path / "tool" / "site-packages"
    tool.mkdir(parents=True)
    env_file = tool / ".env"
    env_text = (
        f"DOCTOR_TEST_DATA={ready_data.as_posix()}\nF1_STRAT_DATA_ROOT=${{DOCTOR_TEST_DATA}}\n"
    )
    env_file.write_text(env_text, encoding="utf-8")
    before = dict(os.environ)

    assert doctor.run_doctor(tool) == 0

    output = capsys.readouterr().out
    assert "installed tool" in output
    assert "[WARN] Telemetry" in output
    assert str(ready_data) not in output
    assert "GiB free on the data volume" in output
    assert "CPU (CUDA unavailable)" in output
    assert "none configured" in output
    assert env_file.read_text(encoding="utf-8") == env_text
    assert dict(os.environ) == before


def test_source_requires_initialized_submodule_and_supported_race(
    tmp_path: Path,
    ready_data: Path,
    cpu_environment: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".git").write_text("gitdir: worktree", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (ready_data / "raw/2025/Melbourne/metadata.json").write_text('{"year": 2024}', encoding="utf-8")
    missing = (
        "processed/laps_featured_2025.parquet",
        "processed/circuit_clustering/circuit_clusters_k4.parquet",
        "processed/sc_labeled/sc_labeled_2023_2025.parquet",
    )
    for asset in missing:
        (ready_data / asset).unlink()
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(ready_data))

    assert doctor.run_doctor(tmp_path) == 1

    output = capsys.readouterr().out
    assert "source checkout" in output
    assert "[FAIL] Telemetry" in output
    assert "git submodule update --init" in output
    assert "raw/2025/<race>" in output
    for asset in missing:
        assert asset in output


def test_empty_cache_reports_low_disk_space(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / "data"

    def disk_usage(path: Path) -> SimpleNamespace:
        assert path == tmp_path
        return SimpleNamespace(free=14 * 1024**3)

    monkeypatch.setattr(doctor.shutil, "disk_usage", disk_usage)

    assert not doctor._check_data({"F1_STRAT_DATA_ROOT": str(data)})
    assert "[WARN] Disk space - 14.0 GiB free" in capsys.readouterr().out
    assert not data.exists()


def test_doctor_uses_process_values_before_dotenv_without_showing_key(
    tmp_path: Path,
    ready_data: Path,
    cpu_environment: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "dummy-private-openai-value"
    wrong_root = tmp_path / "missing"
    env = tmp_path / ".env"
    env.write_text(
        f"F1_STRAT_DATA_ROOT={wrong_root.as_posix()}\n"
        f"F1_LLM_PROVIDER=openai\nOPENAI_API_KEY={secret}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(ready_data))

    assert doctor.run_doctor(tmp_path) == 0
    output = capsys.readouterr().out
    assert "OPENAI_API_KEY present" in output
    assert secret not in output
    assert not wrong_root.exists()

    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert doctor.run_doctor(tmp_path) == 1
    output = capsys.readouterr().out
    assert "[FAIL] OpenAI" in output
    assert secret not in output

    monkeypatch.setenv("F1_LLM_PROVIDER", "")
    assert doctor.run_doctor(tmp_path) == 0
    assert "none configured" in capsys.readouterr().out

    monkeypatch.delenv("F1_STRAT_DATA_ROOT")
    monkeypatch.delenv("OPENAI_API_KEY")
    env.write_text(
        f"OPENAI_API_KEY={secret}\nF1_STRAT_DATA_ROOT={tmp_path.as_posix()}/${{OPENAI_API_KEY}}/data\n",
        encoding="utf-8",
    )
    assert doctor.run_doctor(tmp_path) == 1
    assert secret not in capsys.readouterr().out


@pytest.mark.parametrize("host", ["localhost", "[::1]", "https://example.test", "192.0.2.1"])
def test_lm_studio_uses_only_bounded_numeric_loopback(
    host: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    endpoints = []

    class UnreachableSocket:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def settimeout(self, seconds):
            assert 0 < seconds <= 1

        def connect(self, endpoint):
            endpoints.append(endpoint)
            raise TimeoutError

    monkeypatch.setattr(socket, "socket", lambda *args: UnreachableSocket())

    assert doctor._check_provider({"F1_LLM_PROVIDER": "lmstudio", "LM_STUDIO_HOST": host})
    output = capsys.readouterr().out
    if host == "localhost":
        assert endpoints == [("127.0.0.1", 1234), ("::1", 1234)]
    elif host == "[::1]":
        assert endpoints == [("::1", 1234)]
    else:
        assert endpoints == []
        assert "probe skipped" in output
        assert host not in output
