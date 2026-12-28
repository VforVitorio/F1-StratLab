"""Check the real Arcade startup boundaries without network access."""

import sys
import threading

import pandas as pd
import pytest

from src.arcade import strategy_setup
from src.f1_strat_manager import data_cache
from src.nlp.radio_runner import RadioPipelineRunner, WhisperTranscriber
from src.strategy import startup


def test_season_read_overlaps_shared_warmup_and_propagates_errors(monkeypatch):
    barrier = threading.Barrier(2, timeout=5)
    owner = threading.current_thread()
    readers = []

    def read(year):
        readers.append(threading.current_thread())
        barrier.wait()
        raise OSError("bad season")

    def warm(profile, *, warm_nlp):
        assert threading.current_thread() is owner
        assert profile == "no-llm" and not warm_nlp
        barrier.wait()

    monkeypatch.setitem(sys.modules, "src.arcade.strategy_pipeline", object())
    monkeypatch.setattr(strategy_setup, "load_laps_df", read)
    monkeypatch.setattr(startup, "prewarm_models", warm)
    with pytest.raises(OSError, match="bad season"):
        strategy_setup.prepare_laps(2025, no_llm=True)
    assert len(readers) == 1 and not readers[0].is_alive()


def test_cancel_between_clips_keeps_completed_transcripts(monkeypatch, tmp_path):
    folder = tmp_path / "processed/race_radios/2025/australia"
    folder.mkdir(parents=True)
    pd.DataFrame({"audio_path": ["one", "two"], "lap_number": [1, 2]}).to_parquet(
        folder / "radios.parquet"
    )
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)

    monkeypatch.setattr(data_cache, "ensure_radio_corpus", lambda *_, **kw: None)
    stopped = threading.Event()
    attempts = []

    def transcribe(self, path):
        attempts.append(path.name)
        stopped.set()
        return {"text": "Copy", "model": self.model_name}

    monkeypatch.delenv("F1_STRAT_RADIO_MODE", raising=False)
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    frame = pd.DataFrame([{"GP_Name": "Melbourne", "DriverNumber": 4, "Driver": "NOR"}])
    runner = strategy_setup.load_radio_corpus(2025, "Melbourne", frame, stopped.is_set)
    assert runner is not None
    cached = RadioPipelineRunner(2025, "Melbourne", frame, tmp_path, eager_transcribe=False)
    assert list(cached.transcripts) == ["one"]
    assert cached.transcripts["one"]["text"] == "Copy"
    assert attempts == ["one"]


def test_failed_audio_download_keeps_local_race_control(monkeypatch, tmp_path):
    folder = tmp_path / "processed/race_radios/2025/australia"
    folder.mkdir(parents=True)
    pd.DataFrame([{"lap_number": 2, "message": "SAFETY CAR DEPLOYED"}]).to_parquet(
        folder / "rcm.parquet"
    )
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)

    def unavailable(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(data_cache, "ensure_radio_corpus", unavailable)
    runner = startup.load_radio(2025, "Melbourne", pd.DataFrame(), "turbo")
    assert runner.radios_for_lap(2)[1][0]["message"] == "SAFETY CAR DEPLOYED"


def test_no_worker_slot_runs_both_stages_once(monkeypatch):
    calls = []
    frame = pd.DataFrame()

    def unavailable(*args, **kwargs):
        raise RuntimeError("no worker slot")

    def load(year):
        calls.append(year)
        return frame

    monkeypatch.setattr(strategy_setup.ThreadPoolExecutor, "submit", unavailable)
    monkeypatch.setattr(strategy_setup, "load_laps_df", load)
    monkeypatch.setattr(strategy_setup, "_warm_models", calls.append)
    assert strategy_setup.prepare_laps(2025, no_llm=False) is frame
    assert calls == [2025, "rich"]
