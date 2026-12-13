"""Exercise local RAG reopen and failure across requests in a spawned worker."""

from __future__ import annotations

import multiprocessing
import os
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest
from qdrant_client import QdrantClient, models

from scripts.cli.run_result import RunResult
from scripts.cli.worker import PersistentSimulationWorker
from scripts.f1_sim import parse_and_validate

_ROOT = Path(__file__).resolve().parents[2]
_COLLECTION = "fia_regulations"
_PASSAGE = "The safety car enters the pit lane."
_VECTOR = [1.0] + [0.0] * 1023


class _TestEncoder:
    """Give the real retriever a deterministic vector without model weights."""

    def __init__(self, _model: str) -> None:
        pass

    def encode(self, _text: str, *, normalize_embeddings: bool) -> np.ndarray:
        return np.array(_VECTOR)


def _block_network(event: str, _args: tuple[object, ...]) -> None:
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
        raise RuntimeError(f"Unexpected network access in offline worker: {event}")


def _install_worker_lap(store_path: str) -> None:
    """Replace only the strategy decision so each real lap requests RAG."""
    sys.addaudithook(_block_network)
    from src.rag.retriever import RagConfig, get_retriever
    from src.strategy.inference import engine

    RagConfig.qdrant_path = property(lambda _config: Path(store_path))
    original_encoder = None

    def run_lap(_state, _laps_df, _lap_state, *, profile, memory):
        nonlocal original_encoder
        assert profile == "no-llm"
        retriever = get_retriever()
        if original_encoder is None:
            original_encoder = retriever._encoder
        assert retriever._encoder is original_encoder

        chunks = retriever.query("Safety car procedure", top_k=1, year=2025)
        assert [chunk.text for chunk in chunks] == [_PASSAGE], chunks
        recommendation = engine.StrategyRecommendation(
            action="STAY_OUT",
            confidence=0.75,
            reasoning=chunks[0].text,
            scenario_scores={"STAY_OUT": 0.75},
        )
        outputs = {
            "pace_out": None,
            "tire_out": None,
            "situation_out": None,
            "pit_out": None,
            "radio_out": None,
            "regulation_context": chunks[0].text,
        }
        return recommendation, outputs, {}

    engine.run_lap = run_lap


def _seed_store(path: Path) -> None:
    # Keep the match away from the retriever's inclusive cosine score bounds.
    passage_vector = [0.8, 0.6, *_VECTOR[2:]]
    with closing(QdrantClient(path=str(path))) as client:
        client.create_collection(
            _COLLECTION,
            vectors_config=models.VectorParams(size=len(_VECTOR), distance=models.Distance.COSINE),
        )
        client.upsert(
            _COLLECTION,
            points=[
                models.PointStruct(
                    id=1, vector=passage_vector, payload={"text": _PASSAGE, "year": 2025}
                )
            ],
        )


def _query_in_independent_process(path: Path) -> None:
    # Isolated mode keeps this Qdrant-only probe outside the worker bootstrap.
    probe = f"""
import sys
from contextlib import closing
from qdrant_client import QdrantClient

with closing(QdrantClient(path=sys.argv[1])) as client:
    point, = client.query_points({_COLLECTION!r}, query={_VECTOR!r}, limit=1).points
    print(point.payload["text"])
"""
    completed = subprocess.run(
        [sys.executable, "-I", "-B", "-c", probe, str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == _PASSAGE


def _assert_clean_run(result: RunResult, lap_count: int) -> None:
    assert not result.used_fallback
    assert result.process_status == 0
    assert result.provider is None
    assert result.worker_healthy is True
    assert result.lap_status_counts == {"OK": lap_count, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0}


@pytest.mark.data
def test_worker_reuses_encoder_and_retires_on_incompatible_qdrant_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """Keep the original encoder until a real store validation error retires the child."""
    data_root = _ROOT.parents[1] / "data" if _ROOT.parent.name == ".worktrees" else _ROOT / "data"
    raw_dir = data_root / "raw" / "2025"
    featured = data_root / "processed" / "laps_featured_2025.parquet"
    required = [raw_dir / "Melbourne" / name for name in ("metadata.json", "laps.parquet")]
    for path in [*required, featured]:
        if not path.is_file():
            pytest.skip(f"Local Melbourne 2025 data missing: {path.relative_to(data_root)}")
    # Importing the unchanged engine loads these agent configurations.
    for artifact in (
        "tire_degradation/routing_config.json",
        "overtake_probability/lgbm_overtake_v1.pkl",
        "safety_car_probability/lgbm_sc_v1.pkl",
        "pit_prediction/hist_pit_p50_v1.pkl",
    ):
        if not (data_root / "models" / artifact).is_file():
            pytest.skip(f"Local strategy model artifact missing: {artifact}")

    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    lap_start, lap_end = 5, 7
    t0_ns = time.perf_counter_ns()
    args = parse_and_validate(
        [
            "Melbourne",
            "NOR",
            "McLaren",
            "--raw-dir",
            str(raw_dir),
            "--featured",
            str(featured),
            "--laps",
            f"{lap_start}-{lap_end}",
            "--no-first-run",
            "--no-llm",
            "--no-real-radios",
            "--verbose",
        ]
    )
    lap_count = lap_end - lap_start + 1

    store = tmp_path / "qdrant_local"
    _seed_store(store)
    # Spawn restores the parent's sys.path after sitecustomize, so import the shim now.
    (tmp_path / "sitecustomize.py").write_text(
        "import sentence_transformers\n"
        f"from {Path(__file__).stem} import _install_worker_lap\n"
        f"_install_worker_lap({str(store)!r})\n",
        encoding="utf-8",
    )
    (tmp_path / "sentence_transformers.py").write_text(
        f"from {Path(__file__).stem} import _TestEncoder as SentenceTransformer\n",
        encoding="utf-8",
    )
    pythonpath = (tmp_path, _ROOT, Path(__file__).parent)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(map(str, pythonpath)), prepend=os.pathsep)
    fallback_trace = tmp_path / "fallback"
    fallback = [
        sys.executable,
        "-I",
        "-c",
        "from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
        str(fallback_trace),
    ]

    with PersistentSimulationWorker() as worker:
        first = worker.run(args, fallback, request_id="cold", t0_ns=t0_ns)
        _assert_clean_run(first, lap_count)
        child = worker._process
        assert child is not None and child.is_alive()

        _query_in_independent_process(store)
        assert child.is_alive()

        second = worker.run(args, fallback, request_id="warm", t0_ns=time.perf_counter_ns())
        _assert_clean_run(second, lap_count)
        assert second.worker_pid == first.worker_pid == child.pid
        # A writer can replace the schema while the original worker is idle.
        with closing(QdrantClient(path=str(store))) as client:
            client.delete_collection(_COLLECTION)
            client.create_collection(
                _COLLECTION,
                vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
            )

        failure = worker.run(
            args, fallback, request_id="invalid-store", t0_ns=time.perf_counter_ns()
        )
        assert failure.worker_pid == first.worker_pid
        assert failure.process_status == 0  # PMV exit status after recoverable lap errors.
        assert failure.lap_status_counts == {"OK": 0, "ERROR": lap_count, "DNF": 0, "INCOMPLETE": 0}
        assert failure.worker_healthy is False
        assert not failure.used_fallback and not fallback_trace.exists()
        assert worker._process is None
        assert failure.worker_pid not in {
            process.pid for process in multiprocessing.active_children()
        }

    assert "Incompatible Qdrant vector dimension 2" in capfd.readouterr().out
    with closing(QdrantClient(path=str(store))) as client:
        assert client.collection_exists(_COLLECTION)

    counts = (first.resource_construction_counts, second.resource_construction_counts)
    assert tuple(run.get("RAG.encoder") for run in counts) == (1, 0), counts
