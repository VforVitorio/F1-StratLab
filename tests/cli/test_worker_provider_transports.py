"""Run the real orchestrator client against a deterministic HTTPX transport."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.cli.provider_probe import resolve_data_root

ROOT = Path(__file__).resolve().parents[2]
PROBE = Path(__file__).with_name("provider_probe.py")
GUARD_DIR = Path(__file__).parent / "offline_probe"
MARKER = "PROVIDER_PROBE:"
REQUIRED_MODELS = (
    "models/tire_degradation/routing_config.json",
    "models/overtake_probability/lgbm_overtake_v1.pkl",
    "models/pit_prediction/hist_pit_p50_v1.pkl",
)


def test_data_root_resolves_checkout_and_unpopulated_worktree(tmp_path, monkeypatch):
    monkeypatch.delenv("F1_STRAT_DATA_ROOT", raising=False)
    checkout = tmp_path / "checkout"
    worktree = tmp_path / "worktree"
    metadata = checkout / ".git/worktrees/probe"
    metadata.mkdir(parents=True)
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {metadata.as_posix()}\n", encoding="utf-8")
    (metadata / "commondir").write_text("../..\n", encoding="utf-8")
    assert resolve_data_root(checkout) == checkout / "data"
    assert resolve_data_root(worktree) == checkout / "data"
    local_marker = worktree / "data" / REQUIRED_MODELS[0]
    local_marker.parent.mkdir(parents=True)
    local_marker.touch()
    assert resolve_data_root(worktree) == worktree / "data"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "override"))
    assert resolve_data_root(worktree) == tmp_path / "override"


def test_offline_startup_records_constructor_and_blocks_dns_and_socket(tmp_path):
    for channel in ("network", "guards", "constructors", "http"):
        (tmp_path / f"{channel}.jsonl").touch()
    script = """
import socket

from langchain_openai import ChatOpenAI

ChatOpenAI(model="gpt-4.1-mini")
with socket.socket() as sock:
    for call in (lambda: socket.getaddrinfo("offline-probe.invalid", 80),
                 lambda: sock.connect(("127.0.0.1", 1))):
        try:
            call()
        except OSError as error:
            assert "Live network access is disabled" in str(error)
        else:
            raise AssertionError("offline guard was not active")
"""
    started = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=ROOT,
        env=os.environ
        | {
            "F1_WORKER_EVIDENCE_DIR": str(tmp_path),
            "OPENAI_API_KEY": "test-key",
            "PYTHONPATH": str(GUARD_DIR),
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert started.returncode == 0, started.stderr
    ready = json.loads((tmp_path / "guards.jsonl").read_text())
    constructor = json.loads((tmp_path / "constructors.jsonl").read_text())
    blocked = [json.loads(line) for line in (tmp_path / "network.jsonl").read_text().splitlines()]
    assert constructor["model"] == "gpt-4.1-mini"
    assert constructor["pid"] == ready["pid"]
    assert [row["blocked"] for row in blocked] == ["getaddrinfo", "connect"]
    assert (tmp_path / "http.jsonl").read_bytes() == b""


@pytest.mark.data
def test_spawned_provider_clients_use_configured_endpoint_without_network(tmp_path) -> None:
    data_root = resolve_data_root(ROOT)
    missing = [path for path in REQUIRED_MODELS if not (data_root / path).is_file()]
    if missing:
        pytest.skip(f"local agent model files are missing: {missing[0]}")
    for channel in ("network", "guards", "constructors", "http", "progress"):
        (tmp_path / f"{channel}.jsonl").touch()
    completed = subprocess.run(
        [sys.executable, "-B", str(PROBE)],
        cwd=ROOT,
        env={
            **os.environ,
            "F1_STRAT_DATA_ROOT": str(data_root),
            "OPENAI_API_KEY": "test-key",
            "F1_WORKER_EVIDENCE_DIR": str(tmp_path),
            "PYTHONPATH": str(GUARD_DIR),
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, f"{completed.stdout}\n{completed.stderr}"
    marker = next(
        (line[len(MARKER) :] for line in completed.stdout.splitlines() if line.startswith(MARKER)),
        None,
    )
    assert marker is not None, f"provider probe returned no result: {completed.stdout}"
    results = json.loads(marker)

    openai = results["openai"]
    assert openai["provider"] == "openai"
    assert openai["profile"] == "rich"
    assert openai["constructors"] == [
        {"model": "gpt-4.1-mini", "base_url": "default"},
        {"model": "gpt-5.4-mini", "base_url": "default"},
        {"model": "gpt-4.1-mini", "base_url": "default"},
        {"model": "gpt-4.1-mini", "base_url": "default"},
    ]
    assert len(openai["requests"]) == 3
    assert all(
        request["url"].startswith("https://api.openai.com/v1/chat/completions")
        for request in openai["requests"]
    )
    assert [request["model"] for request in openai["requests"]] == [
        "gpt-4.1-mini",
        "gpt-5.4-mini",
        "gpt-5.4-mini",
    ]

    lmstudio = results["lmstudio"]
    assert lmstudio["provider"] == "lmstudio"
    assert lmstudio["profile"] == "rich"
    assert lmstudio["constructors"] == [
        {"model": "gpt-4.1-mini", "base_url": "http://localhost:1234/v1"},
        {"model": "gpt-5.4-mini", "base_url": "http://localhost:1234/v1"},
        {"model": "gpt-4.1-mini", "base_url": "http://localhost:1234/v1"},
        {"model": "gpt-4.1-mini", "base_url": "http://localhost:1234/v1"},
    ]
    assert len(lmstudio["requests"]) == 3
    assert all(
        request["url"].startswith("http://localhost:1234/v1/chat/completions")
        for request in lmstudio["requests"]
    )
    assert [request["model"] for request in lmstudio["requests"]] == [
        "gpt-4.1-mini",
        "gpt-5.4-mini",
        "gpt-5.4-mini",
    ]

    no_llm = results["no-llm"]
    assert no_llm["provider"] is None
    assert no_llm["profile"] == "no-llm"
    assert no_llm["constructors"] == []
    assert no_llm["requests"] == []
    assert all(not result["blocked_network"] for result in results.values())
    assert len({result["pid"] for result in results.values()}) == 3
    guards = [
        json.loads(line)
        for line in (tmp_path / "guards.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    network = [
        json.loads(line)
        for line in (tmp_path / "network.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    guarded_pids = {event["pid"] for event in guards}
    assert {result["pid"] for result in results.values()} <= guarded_pids
    assert network == []
