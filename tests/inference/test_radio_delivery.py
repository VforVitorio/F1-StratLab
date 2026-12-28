"""Private radio caches and lap-specific playback."""

import json

import pandas as pd
import pytest

from src.f1_strat_manager import data_cache, radio_cache
from src.nlp.radio_runner import RadioPipelineRunner, WhisperTranscriber


def _race(root):
    folder = root / "processed/race_radios/2025/italy_monza"
    folder.mkdir(parents=True)
    data = [
        {
            "lap_number": lap,
            "driver_number": 4,
            "audio_path": None,
            "recording_url": f"https://livetiming.formula1.com/static/2025/Italy/TeamRadio/LANNOR01_4_20250907_15042{lap}.mp3",
        }
        for lap in (1, 2)
    ]
    pd.DataFrame(data).to_parquet(folder / "radios.parquet")
    pd.DataFrame().to_parquet(folder / "rcm.parquet")
    return pd.DataFrame([{"GP_Name": "Monza", "DriverNumber": 4, "Driver": "NOR"}])


def _key(lap):
    return f"2025/italy_monza/driver_4/LANNOR01_4_20250907_15042{lap}.mp3"


def test_private_cache_is_read_without_audio_or_retranscription(tmp_path, monkeypatch):
    root = tmp_path / "custom"
    frame = _race(root)
    private = tmp_path / "private"
    path = private / "2025/italy_monza/transcripts.json"
    path.parent.mkdir(parents=True)
    original = json.dumps({_key(n): {"text": f"Lap {n}", "model": "turbo"} for n in (1, 2)})
    path.write_text(original)
    monkeypatch.setenv("F1_STRAT_TRANSCRIPTS_ROOT", str(private))
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(root))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)

    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected download or transcription")

    monkeypatch.setattr(data_cache, "_snapshot_download", unexpected)
    monkeypatch.setattr(WhisperTranscriber, "transcribe", unexpected)
    for cached in (False, True):
        if cached:
            clip = root / "raw/radio_audio" / _key(1)
            clip.parent.mkdir(parents=True)
            clip.touch()
        data_cache.ensure_radio_corpus(2025, "Monza")
        runner = RadioPipelineRunner(2025, "Monza", frame, root)
        assert [m["text"] for m in runner.radios_for_lap(1)[0]] == ["Lap 1"]
        assert [m["text"] for m in runner.radios_for_lap(2)[0]] == ["Lap 2"]
    assert path.read_text() == original
    assert not (root / "processed/radio_nlp").exists()


def test_on_arrival_only_transcribes_missing_audio_for_the_requested_lap(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    seen = []

    def transcribe(self, audio_path):
        seen.append(audio_path.name)
        return {"text": "Copy", "duration_s": 1.0, "model": "turbo"}

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert seen == []
    for lap in (1, 1, 2):
        assert runner.radios_for_lap(lap)[0][0]["text"] == "Copy"
        assert len(seen) == lap
    assert seen == [_key(n).split("/")[-1] for n in (1, 2)]


def _timed_race(tmp_path):
    frame = _race(tmp_path)
    table = tmp_path / "processed/race_radios/2025/italy_monza/radios.parquet"
    rows = pd.read_parquet(table)
    rows["date"] = pd.to_datetime(["2025-09-07T13:00:10Z", "2025-09-07T13:02:32Z"])
    rows.to_parquet(table)
    raw = tmp_path / "raw/2025/Monza/laps.parquet"
    raw.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "Driver": ["NOR", "NOR", "VER", "VER", "VER", "VER"],
            "DriverNumber": ["4", "4", "1", "1", "1", "1"],
            "LapNumber": [1, 2, 1, 2, 3, 4],
            "Time": pd.to_timedelta([80, 165, 75, 150, 225, 300], unit="s"),
            "LapStartTime": pd.to_timedelta([0, 80, 0, 75, 150, 225], unit="s"),
        }
    ).to_parquet(raw)
    return frame, raw


def test_sender_finishing_later_cannot_inform_an_earlier_decision(tmp_path):
    frame, _ = _timed_race(tmp_path)
    cli = RadioPipelineRunner(2025, "Monza", frame, tmp_path, eager_transcribe=False)
    arcade = RadioPipelineRunner(
        2025, "Monza", frame, tmp_path, eager_transcribe=False, playback_driver="VER"
    )
    read_only = RadioPipelineRunner(2025, "Monza", frame, tmp_path, disable_transcription=True)
    assert [len(cli.radios_for_lap(n)[0]) for n in range(1, 5)] == [0, 1, 1, 0]
    assert [len(arcade.radios_for_lap(n)[0]) for n in range(1, 5)] == [0, 0, 1, 1]
    assert [len(read_only.radios_for_lap(n)[0]) for n in (1, 3, 2, 1)] == [0, 1, 1, 0]


def test_late_recognition_at_225_waits_past_viewer_start_at_150(tmp_path, monkeypatch):
    frame, raw = _timed_race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    clip = tmp_path / "raw/radio_audio" / _key(1)
    clip.parent.mkdir(parents=True)
    calls = []

    def transcribe(self, audio_path):
        calls.append((self.model_name, audio_path.name))
        if not audio_path.is_file():
            raise FileNotFoundError()
        return {"text": "Copy", "model": self.model_name}

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert runner.radios_for_lap(1)[0] == []
    assert [row["text"] for row in runner.radios_for_lap(2)[0]] == [""]
    clip.touch()
    delivered = runner.radios_for_lap(3)[0]
    assert [(row["lap"], row["text"]) for row in delivered] == [(1, "Copy"), (2, "")]
    assert runner.radios_for_lap(2)[0] == []

    # A fresh session with another preset can recognize the clip at its natural lap.
    tiny = RadioPipelineRunner(2025, "Monza", frame, tmp_path, whisper_model_name="tiny")
    assert tiny.radios_for_lap(1)[0] == []
    assert tiny.radios_for_lap(2)[0][0]["text"] == "Copy"
    clip.unlink()

    warm = RadioPipelineRunner(2025, "Monza", frame, tmp_path, disable_transcription=True)
    assert warm.radios_for_lap(2)[0] == []
    assert warm.radios_for_lap(3)[0] == delivered
    assert warm.radios_for_lap(2)[0] == []

    viewer = RadioPipelineRunner(
        2025, "Monza", frame, tmp_path, disable_transcription=True, playback_driver="VER"
    )
    for lap, expected in ((3, []), (4, delivered), (3, []), (4, delivered)):
        assert viewer.radios_for_lap(lap)[0] == expected

    for model, seconds in (("turbo", 225), ("tiny", 150)):
        cached = radio_cache.read_local_transcripts(runner._cache_path, model=model)[_key(1)]
        assert cached["ready_session_ns"] == pd.Timedelta(seconds=seconds).value

    # A missing destination cutoff cannot reveal a timed entry.
    laps = pd.read_parquet(raw)
    laps.loc[laps.LapNumber == 3, "LapStartTime"] = pd.NaT
    laps.to_parquet(raw)
    viewer = RadioPipelineRunner(
        2025, "Monza", frame, tmp_path, disable_transcription=True, playback_driver="VER"
    )
    assert viewer.radios_for_lap(3)[0] == []
    assert viewer.radios_for_lap(4)[0] == delivered
    retired_viewer = RadioPipelineRunner(
        2025, "Monza", frame, tmp_path, disable_transcription=True, playback_driver="NOR"
    )
    assert all(not retired_viewer.radios_for_lap(lap)[0] for lap in (2, 3, 4))
    assert len(calls) == 4


def test_late_recognition_at_240_waits_past_first_finish_at_225(tmp_path, monkeypatch):
    frame, raw = _timed_race(tmp_path)
    laps = pd.read_parquet(raw)
    slow = pd.DataFrame(
        {
            "Driver": ["PIA"] * 3,
            "DriverNumber": ["81"] * 3,
            "LapNumber": [1, 2, 3],
            "Time": pd.to_timedelta([120, 240, 360], unit="s"),
            "LapStartTime": pd.to_timedelta([0, 120, 240], unit="s"),
        }
    )
    pd.concat([laps, slow], ignore_index=True).to_parquet(raw)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    clip = tmp_path / "raw/radio_audio" / _key(1)
    clip.parent.mkdir(parents=True)

    def transcribe(self, audio_path):
        if not audio_path.is_file():
            raise FileNotFoundError()
        return {"text": "Copy", "model": self.model_name}

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    viewer = RadioPipelineRunner(2025, "Monza", frame, tmp_path, playback_driver="PIA")
    assert [row["text"] for row in viewer.radios_for_lap(2)[0]] == [""]
    clip.touch()
    assert [row["lap"] for row in viewer.radios_for_lap(3)[0] if row["text"]] == [1]
    assert not viewer.radios_for_lap(2)[0]

    for playback_driver, eligible_lap in (("PIA", 3), (None, 4)):
        replay = RadioPipelineRunner(
            2025,
            "Monza",
            frame,
            tmp_path,
            disable_transcription=True,
            playback_driver=playback_driver,
        )
        for lap in (eligible_lap - 1, eligible_lap, eligible_lap - 1, eligible_lap):
            delivered = [row["lap"] for row in replay.radios_for_lap(lap)[0] if row["text"]]
            assert delivered == ([1] if lap == eligible_lap else [])
    cached = radio_cache.read_local_transcripts(viewer._cache_path, model="turbo")[_key(1)]
    assert cached["ready_session_ns"] == pd.Timedelta(seconds=240).value

    laps.drop(columns="Time").to_parquet(raw)
    untimed = RadioPipelineRunner(2025, "Monza", frame, tmp_path, disable_transcription=True)
    assert not any(row["text"] for lap in range(1, 5) for row in untimed.radios_for_lap(lap)[0])


def test_duplicate_clip_does_not_retry_on_decode_error_or_after_a_seek(tmp_path, monkeypatch):
    frame, _ = _timed_race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    table = tmp_path / "processed/race_radios/2025/italy_monza/radios.parquet"
    rows = pd.read_parquet(table).iloc[[0, 0]]
    rows.to_parquet(table, index=False)
    clip = tmp_path / "raw/radio_audio" / _key(1)
    clip.parent.mkdir(parents=True)
    calls = []

    def transcribe(self, audio_path):
        calls.append(audio_path)
        if not audio_path.is_file():
            raise FileNotFoundError()
        raise ValueError("Invalid audio")

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert [row["text"] for row in runner.radios_for_lap(2)[0]] == ["", ""]
    clip.touch()
    assert runner.radios_for_lap(4)[0] == []
    assert len(calls) == 1

    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert [row["text"] for row in runner.radios_for_lap(2)[0]] == ["", ""]
    assert runner.radios_for_lap(3)[0] == []
    assert runner.radios_for_lap(4)[0] == []
    assert len(calls) == 2


def test_missing_recordings_are_not_downloaded_again_or_confused_with_another_gp(
    tmp_path, monkeypatch
):
    _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    attempts = []

    def fetch(patterns, **kwargs):
        attempts.append(patterns)
        path = tmp_path / "raw/radio_audio" / _key(1)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"clip")

    monkeypatch.setattr(data_cache, "_snapshot_download", fetch)
    for _ in range(2):
        data_cache.ensure_radio_corpus(2025, "Monza")
    assert attempts == [[f"data/raw/radio_audio/{_key(n)}" for n in (1, 2)]]


def test_retryable_results_and_unusable_legacy_text(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    path = runner._cache_path
    legacy = {"text": "Suppressed", "quality": "unintelligible"}
    radio_cache.save_transcripts(path, {_key(2): legacy})
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    calls = iter((FileNotFoundError(), {}, {"text": "", "status": "silence", "model": "turbo"}))

    def transcribe(self, audio_path):
        assert audio_path.name == _key(1).split("/")[-1]
        result = next(calls)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    for status in ("missing_audio", "transcription_failed", "silence", "silence"):
        row = runner.radios_for_lap(1)[0][0]
        assert set(row) == {"driver", "lap", "text", "timestamp"}
        assert row["text"] == ""
        assert json.loads(path.read_text())[_key(1)]["status"] == status
        if status == "missing_audio":
            assert runner.radios_for_lap(2)[0][0]["text"] == ""
            assert runner.radios_for_lap(1)[0][0]["text"] == ""
            assert json.loads(path.read_text())[_key(1)]["status"] == status
            runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    warm = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert warm.radios_for_lap(1)[0][0]["text"] == ""
    assert json.loads(path.read_text())[_key(2)] == legacy


def test_preset_switch_keeps_both_good_results_and_private_scores(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    legacy = {"text": "Original", "model": "turbo", "custom": {"old": True}}
    segment = {"avg_logprob": -0.3, "no_speech_prob": 0.1, "compression_ratio": 1.2}
    new = {"text": "New", "model": "tiny", "status": "ok", "segments": [segment]}
    registry = RadioPipelineRunner(2025, "Monza", frame, tmp_path)._cache_path
    radio_cache.save_transcripts(registry, {_key(1): legacy})
    attempted = []

    def transcribe(self, audio_path):
        attempted.append(self.model_name)
        return new

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    for model, expected in (("tiny", "New"), ("turbo", "Original"), ("tiny", "New")):
        runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path, whisper_model_name=model)
        assert runner.radios_for_lap(1)[0][0]["text"] == expected
    assert attempted == ["tiny"]
    stored = json.loads(registry.read_text())[_key(1)]
    untimed_gate = {"ready_lap": 1, "ready_session_ns": None, "ready_driver": None}
    assert stored.pop("alternates") == {"tiny": {**new, **untimed_gate}}
    assert stored == legacy
    other_clock = RadioPipelineRunner(
        2025,
        "Monza",
        frame,
        tmp_path,
        whisper_model_name="tiny",
        disable_transcription=True,
        playback_driver="NOR",
    )
    assert other_clock.radios_for_lap(1)[0] == []


def test_failed_atomic_write_leaves_good_entries_and_retries_only_the_save(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    path = runner._cache_path
    good = {"text": "Original", "model": "turbo", "extra": {"preserved": True}}
    radio_cache.save_transcripts(path, {_key(2): good})
    original = path.read_bytes()
    transcribed = []

    def transcribe(self, audio_path):
        transcribed.append(audio_path)
        return {"text": "New", "model": "turbo", "status": "ok"}

    def fail_replace(*args):
        raise OSError("Write interrupted")

    monkeypatch.setattr(WhisperTranscriber, "transcribe", transcribe)
    with monkeypatch.context() as patch:
        patch.setattr(radio_cache.os, "replace", fail_replace)
        assert runner.radios_for_lap(1)[0][0]["text"] == "New"
        assert path.read_bytes() == original
    assert runner.radios_for_lap(1)[0][0]["text"] == "New"
    assert len(transcribed) == 1
    assert json.loads(path.read_text())[_key(2)] == good


@pytest.mark.parametrize("recover", [False, True], ids=["missing-again", "recovered"])
def test_retrying_primary_preserves_private_alternate(tmp_path, monkeypatch, recover):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    key = _key(1)
    missing = {"text": "", "model": "turbo", "status": "missing_audio"}
    tiny = {
        "text": "Tiny result",
        "model": "tiny",
        "status": "ok",
        "segments": [{"avg_logprob": -0.3, "no_speech_prob": 0.1, "compression_ratio": 1.2}],
    }
    turbo = {"text": "Turbo result", "model": "turbo", "status": "ok"}
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    assert runner.radios_for_lap(1)[0][0]["text"] == ""

    radio_cache.save_transcripts(runner._cache_path, {key: tiny})
    if recover:
        monkeypatch.setattr(WhisperTranscriber, "transcribe", lambda self, path: turbo)
    expected = turbo if recover else missing
    assert runner.radios_for_lap(1)[0][0]["text"] == expected["text"]
    assert radio_cache.read_local_transcripts(runner._cache_path, model="turbo")[key] == {
        **expected,
        **({"ready_lap": 1, "ready_session_ns": None, "ready_driver": None} if recover else {}),
        "alternates": {"tiny": tiny},
    }
    assert radio_cache.read_local_transcripts(runner._cache_path, model="tiny")[key] == tiny


def test_failed_save_retry_cannot_backdate_a_competing_result(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path)
    path = runner._cache_path

    def fail_replace(*args):
        raise PermissionError("Write interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(radio_cache.os, "replace", fail_replace)
        assert runner.radios_for_lap(1)[0][0]["text"] == ""
        assert not path.exists()

    good = {"text": "Competing result", "model": "turbo", "status": "ok"}
    radio_cache.save_transcripts(path, {_key(1): good})
    assert runner.radios_for_lap(2)[0][0]["text"] == ""
    assert runner.radios_for_lap(1)[0][0]["text"] == ""
    stored = radio_cache.read_local_transcripts(path, model="turbo")
    assert stored[_key(1)] == good
    assert stored[_key(2)]["status"] == "missing_audio"
    fresh = RadioPipelineRunner(2025, "Monza", frame, tmp_path, disable_transcription=True)
    assert fresh.radios_for_lap(1)[0][0]["text"] == good["text"]


def test_retry_replaces_alternate_with_mismatched_model_identity(tmp_path, monkeypatch):
    frame = _race(tmp_path)
    monkeypatch.setenv("F1_STRAT_RADIO_MODE", "on-arrival")
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    path = RadioPipelineRunner(2025, "Monza", frame, tmp_path)._cache_path
    key = _key(1)
    turbo = {"text": "Primary", "model": "turbo"}
    base = {"text": "Valid alternate", "model": "base"}
    bad = {"text": "Wrong alternate", "model": "base"}
    radio_cache.save_transcripts(path, {key: {**turbo, "alternates": {"tiny": bad, "base": base}}})
    assert key not in radio_cache.read_local_transcripts(path, model="tiny")

    runner = RadioPipelineRunner(2025, "Monza", frame, tmp_path, whisper_model_name="tiny")
    assert runner.radios_for_lap(1)[0][0]["text"] == ""
    missing = {"text": "", "model": "tiny", "status": "missing_audio"}
    assert radio_cache.read_local_transcripts(path, model="tiny")[key] == missing
    assert radio_cache.read_local_transcripts(path, model="base")[key] == base
    assert json.loads(path.read_text())[key] == {
        **turbo,
        "alternates": {"tiny": missing, "base": base},
    }
