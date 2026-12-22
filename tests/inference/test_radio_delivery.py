"""Private radio caches and lap-specific playback."""

import json

import pandas as pd

from src.f1_strat_manager import data_cache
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


def test_sender_finishing_later_cannot_inform_an_earlier_decision(tmp_path):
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
    cli = RadioPipelineRunner(2025, "Monza", frame, tmp_path, eager_transcribe=False)
    arcade = RadioPipelineRunner(
        2025, "Monza", frame, tmp_path, eager_transcribe=False, playback_driver="VER"
    )
    assert [len(cli.radios_for_lap(n)[0]) for n in range(1, 5)] == [0, 1, 1, 0]
    assert [len(arcade.radios_for_lap(n)[0]) for n in range(1, 5)] == [0, 0, 1, 1]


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
