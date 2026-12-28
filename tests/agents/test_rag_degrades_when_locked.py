"""The standard orchestrator can continue while another client owns the RAG store."""

import logging

import pytest


@pytest.fixture
def orch(plan_agent_artifacts, monkeypatch):
    from src.agents import strategy_orchestrator

    monkeypatch.setattr(strategy_orchestrator, "_rag_unavailable_logged", False)
    return strategy_orchestrator


def test_the_cause_is_named_once_and_not_once_per_lap(orch, monkeypatch, caplog, tmp_path):
    from qdrant_client import QdrantClient

    store = str(tmp_path / "store")

    def read_locked_store(_question, year=None):
        client = QdrantClient(path=store)
        client.close()
        pytest.fail("the second client unexpectedly opened the locked store")

    monkeypatch.setattr(orch, "run_rag_agent", read_locked_store)
    owner = QdrantClient(path=store)
    try:
        with caplog.at_level(logging.WARNING, logger=orch.logger.name):
            assert orch._run_rag_agent_or_degrade("first lap") is None
            assert orch._run_rag_agent_or_degrade("next lap") is None
    finally:
        owner.close()

    locked = [r for r in caplog.records if "regulation store is locked" in r.message]
    assert len(locked) == 1, [r.message for r in caplog.records]
    assert "F1_STRAT_DATA_ROOT" in locked[0].message


def test_a_different_runtime_error_still_surfaces(orch, monkeypatch):
    def broken(_question, year=None):
        raise RuntimeError("collection 'fia_regulations' not found")

    monkeypatch.setattr(orch, "run_rag_agent", broken)
    with pytest.raises(RuntimeError, match="fia_regulations"):
        orch._run_rag_agent_or_degrade("q")


def test_the_season_reaches_the_agent(orch, monkeypatch):
    sentinel = object()

    def retrieve(_question, year=None):
        assert year == 2023
        return sentinel

    monkeypatch.setattr(orch, "run_rag_agent", retrieve)
    assert orch._run_rag_agent_or_degrade("q", year=2023) is sentinel
