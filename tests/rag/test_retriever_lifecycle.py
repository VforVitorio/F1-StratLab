"""Exercise the cached retriever against a persistent local Qdrant store."""

from __future__ import annotations

import multiprocessing
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from json import JSONDecodeError
from multiprocessing.connection import Connection
from multiprocessing.synchronize import Event
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
from qdrant_client import QdrantClient, models
from qdrant_client.local.qdrant_local import META_INFO_FILENAME

from src.rag import retriever as rag
from src.rag.index_manifest import build_manifest, manifest_path, read_manifest, write_manifest
from src.rag.store_lock import is_store_locked

_COLLECTION = "fia_regulations"
_MODEL = "test-encoder"
_VECTOR = [1.0, 0.0]
_PASSAGE = "The safety car enters the pit lane."


class _Encoder:
    def __init__(self, model: str) -> None:
        assert model == _MODEL

    def encode(self, text: str, *, normalize_embeddings: bool) -> np.ndarray:
        return np.array(_VECTOR)


def _populate(client: QdrantClient) -> None:
    client.create_collection(
        _COLLECTION, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE)
    )
    client.upsert(
        _COLLECTION,
        points=[models.PointStruct(id=1, vector=_VECTOR, payload={"text": _PASSAGE})],
    )


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "qdrant_local"
    with closing(QdrantClient(path=str(path))) as client:
        _populate(client)
    write_manifest(
        manifest_path(tmp_path),
        build_manifest(
            collection_name=_COLLECTION,
            embedding_model=_MODEL,
            embedding_dim=2,
            distance="Cosine",
            chunk_size=512,
            chunk_overlap=64,
            documents=(),
            indexed_years=(),
            point_count=1,
        ),
    )
    sentence_transformers = ModuleType("sentence_transformers")
    sentence_transformers.SentenceTransformer = _Encoder
    monkeypatch.setitem(sys.modules, "sentence_transformers", sentence_transformers)
    monkeypatch.setattr(rag, "CFG", rag.RagConfig(embedding_model=_MODEL, embedding_dim=2))
    monkeypatch.setattr(rag.RagConfig, "qdrant_path", property(lambda self: path))
    monkeypatch.setattr(rag, "_storage_unhealthy", False)
    monkeypatch.setattr(rag, "_cached_retriever", None)
    rag.get_retriever.cache_clear()
    yield path
    rag.close_cached_retriever()
    rag.get_retriever.cache_clear()


def _query_while_holding_store(path: Path, connection: Connection, release: Event) -> None:
    with connection, closing(QdrantClient(path=str(path))) as client:
        point = client.query_points(_COLLECTION, query=_VECTOR).points[0]
        connection.send(point.payload["text"])
        release.wait(30)


def test_cached_retriever_releases_store_to_another_process_and_reuses_encoder(store: Path) -> None:
    with ThreadPoolExecutor(max_workers=1) as tools:
        result = tools.submit(rag.query_rag_tool.invoke, {"question": "Safety car procedure"})
        assert _PASSAGE in result.result(timeout=30)
    retriever = rag.get_retriever()
    encoder = retriever._encoder
    assert rag.close_cached_retriever() is True
    assert rag.close_cached_retriever() is True

    spawn = multiprocessing.get_context("spawn")
    parent, child = spawn.Pipe(duplex=False)
    release = spawn.Event()
    process = spawn.Process(target=_query_while_holding_store, args=(store, child, release))
    process.start()
    child.close()
    try:
        assert parent.poll(30), "Second process could not query the released store"
        assert parent.recv() == _PASSAGE
        with pytest.raises(RuntimeError) as caught:
            rag.query_rag_tool.invoke({"question": "Safety car procedure"})
        assert is_store_locked(caught.value)
        assert rag.close_cached_retriever() is True
    finally:
        release.set()
        parent.close()
        process.join(timeout=10)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)

    assert process.exitcode == 0
    assert rag.get_retriever() is retriever
    assert _PASSAGE in rag.query_rag_tool.invoke({"question": "Safety car procedure"})
    assert retriever._encoder is encoder


def test_cleanup_is_lazy_and_initial_lock_allows_a_retry(store: Path) -> None:
    assert rag.close_cached_retriever() is True
    assert rag.get_retriever.cache_info().currsize == 0
    with closing(QdrantClient(path=str(store))):
        with pytest.raises(RuntimeError) as caught:
            rag.get_retriever()
        assert is_store_locked(caught.value)
        assert rag.close_cached_retriever() is True

    assert rag.get_retriever().query("Safety car procedure")[0].text == _PASSAGE


def test_encoder_initialization_failure_releases_store(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_model: str) -> None:
        raise OSError("Encoder unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(sys.modules["sentence_transformers"], "SentenceTransformer", fail)
        with pytest.raises(OSError, match="Encoder unavailable") as caught:
            rag.get_retriever()

    # Keep the original exception's traceback alive while probing the lock.
    assert caught.value.__traceback__ is not None
    with closing(QdrantClient(path=str(store))) as independent:
        assert independent.query_points(_COLLECTION, query=_VECTOR).points[0].id == 1
    assert rag.close_cached_retriever() is False
    with pytest.raises(RuntimeError, match="unhealthy"):
        rag.get_retriever()


def test_corrupt_storage_is_fatal_even_without_a_cached_retriever(store: Path) -> None:
    metadata = store / META_INFO_FILENAME
    valid_metadata = metadata.read_bytes()
    metadata.write_text("{", encoding="utf-8")
    with pytest.raises(JSONDecodeError):
        rag.get_retriever()
    assert rag.close_cached_retriever() is False

    metadata.write_bytes(valid_metadata)
    with closing(QdrantClient(path=str(store))) as independent:
        assert independent.query_points(_COLLECTION, query=_VECTOR).points[0].id == 1
    with pytest.raises(RuntimeError, match="unhealthy"):
        rag.get_retriever()


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ("collection", "not found"),
        ("dimension", "vector dimension"),
        ("manifest", "manifest mismatch"),
    ],
)
def test_incompatible_reopen_releases_store_and_keeps_process_unhealthy(
    store: Path, change: str, error: str
) -> None:
    retriever = rag.get_retriever()
    assert retriever.query("Safety car procedure")[0].text == _PASSAGE
    assert rag.close_cached_retriever() is True
    metadata = manifest_path(store.parent)
    manifest = read_manifest(metadata)
    if change == "manifest":
        write_manifest(metadata, replace(manifest, point_count=2))
    else:
        with closing(QdrantClient(path=str(store))) as client:
            client.delete_collection(_COLLECTION)
            if change == "dimension":
                metadata.unlink()
                client.create_collection(
                    _COLLECTION,
                    vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE),
                )

    with pytest.raises(RuntimeError, match=error) as caught:
        retriever.query("Safety car procedure")
    assert not is_store_locked(caught.value)
    assert rag.close_cached_retriever() is False

    # Repair the store with a separate client while the failure is still live.
    with closing(QdrantClient(path=str(store))) as client:
        if client.collection_exists(_COLLECTION):
            client.delete_collection(_COLLECTION)
        _populate(client)
    write_manifest(metadata, manifest)
    with pytest.raises(RuntimeError, match="unhealthy"):
        rag.get_retriever().query("Safety car procedure")
    assert rag.close_cached_retriever() is False


def test_close_failure_remains_fatal_after_the_lock_is_released(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    retriever = rag.get_retriever()
    close = retriever._client.close
    calls = 0

    def fail_once() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("Could not close the client")
        close()

    monkeypatch.setattr(retriever._client, "close", fail_once)
    assert rag.close_cached_retriever() is False
    with closing(QdrantClient(path=str(store))) as client:
        assert client.query_points(_COLLECTION, query=_VECTOR).points[0].id == 1
    assert rag.close_cached_retriever() is False
    with pytest.raises(RuntimeError, match="unhealthy"):
        retriever.query("Safety car procedure")
