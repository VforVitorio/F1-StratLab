"""Offline checks for the CLI's per-run radio policy."""

from __future__ import annotations

import json
from argparse import Namespace
from io import StringIO
from types import SimpleNamespace

import pandas as pd
import pytest
from rich.console import Console

from scripts.cli import radio
from src.f1_strat_manager import data_cache
from src.nlp import radio_runner


@pytest.fixture
def args():
    return Namespace(
        year=2025,
        gp_name="Melbourne",
        driver="NOR",
        whisper_model="base",
        no_real_radios=False,
        radio_every=2,
    )


@pytest.fixture
def console():
    return Console(file=StringIO(), force_terminal=False, width=160)


def _lap(session, number):
    state = SimpleNamespace(radio_msgs=[], rcm_events=[])
    session.apply_to_lap(
        state, lap_num=number, compound="MEDIUM", tyre_life=23, position=4, gap_ahead=0.8
    )
    return state


@pytest.mark.parametrize("kind", ["SAFETY_CAR", "VIRTUAL_SAFETY_CAR"])
def test_corpus_owns_silent_laps_and_tracker_stays_within_run(
    monkeypatch, tmp_path, args, console, kind
):
    folder = tmp_path / "processed/race_radios/2025/australia"
    folder.mkdir(parents=True)
    (folder / "rcm.parquet").touch()
    calls = []
    laps_df = pd.DataFrame()
    radios = [{"driver": "NOR", "text": "Copy"}, {"driver": "VER", "text": "Understood"}]
    deploy = {"event_type": f"{kind}_DEPLOYED"}
    release = {"event_type": f"{kind}_ENDING"}

    class Corpus:
        slug = "australia"

        def __init__(self, **kwargs):
            calls.append("load")
            assert kwargs.pop("laps_df") is laps_df
            assert kwargs == {
                "year": 2025,
                "gp_name": "Melbourne",
                "data_root": tmp_path,
                "whisper_model_name": "base",
                "eager_transcribe": False,
                "playback_driver": None,
            }

        def prepare_transcripts(self, cancelled):
            calls.append("transcribe")

        def total_radios(self):
            return 2

        def total_rcms(self):
            return 2

        def radios_for_lap(self, lap):
            calls.append(lap)
            return {5: (radios, [deploy]), 7: ([], [release])}.get(lap, ([], []))

    def unexpected_synthetic(*_):
        pytest.fail("A loaded corpus owns even a silent lap")

    monkeypatch.setattr(
        data_cache, "ensure_radio_corpus", lambda year, gp, **kw: calls.append((year, gp))
    )
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)
    monkeypatch.setattr(radio_runner, "RadioPipelineRunner", Corpus)
    monkeypatch.setattr(radio, "_generate_radio_event", unexpected_synthetic)
    monkeypatch.setattr(radio, "_generate_rcm_event", unexpected_synthetic)

    session = radio.RadioSession(args, laps_df, console)
    assert session.corpus_counts == (2, 2)
    assert "radio corpus  : 2 radios + 2 rcms loaded for australia" in console.file.getvalue()
    first = _lap(session, 5)
    assert first.radio_msgs == radios
    assert first.rcm_events == [deploy]

    silent = _lap(session, 6)
    assert silent.radio_msgs == []
    assert silent.rcm_events == [
        {
            "message": f"{kind.replace('_', ' ')} DEPLOYED",
            "category": "SafetyCar",
            "flag": "",
            "lap": 6,
            "scope": "Track",
        }
    ]
    fresh = radio.RadioSession(args, laps_df, console)
    assert _lap(fresh, 6).rcm_events == []
    assert _lap(session, 7).rcm_events == [release]
    assert _lap(session, 8).rcm_events == []
    assert calls == [
        (2025, "Melbourne"),
        "load",
        "transcribe",
        5,
        6,
        (2025, "Melbourne"),
        "load",
        "transcribe",
        6,
        7,
        8,
    ]


@pytest.mark.parametrize("disabled", [True, False], ids=["disabled", "load-failure"])
def test_positive_cadence_falls_back_to_synthetic(monkeypatch, tmp_path, args, console, disabled):
    args.no_real_radios = disabled
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)
    attempts = []

    def ensure_corpus(year, gp, **kwargs):
        attempts.append((year, gp))
        raise OSError("fixture unavailable")

    monkeypatch.setattr(data_cache, "ensure_radio_corpus", ensure_corpus)
    monkeypatch.setattr(radio.random, "random", lambda: 0.1)
    monkeypatch.setattr(radio.random, "choice", lambda choices: choices[0])
    session = radio.RadioSession(args, pd.DataFrame(), console)
    assert session.corpus_counts is None

    laps = [_lap(session, n) for n in (5, 6, 7)]
    assert [len(lap.radio_msgs) for lap in laps] == [0, 1, 0]
    assert [len(lap.rcm_events) for lap in laps] == [0, 1, 0]
    assert laps[1].radio_msgs == [
        {
            "driver": "NOR",
            "lap": 6,
            "text": "Box box box. Tyres are completely gone.",
            "timestamp": None,
        }
    ]
    assert laps[1].rcm_events == [
        {
            "message": "TRACK LIMITS AT TURN 12 — NOTED",
            "flag": "YELLOW",
            "category": "Track Limits",
            "scope": "Track",
            "lap": 6,
            "racing_number": None,
        }
    ]
    if disabled:
        assert attempts == []
        assert console.file.getvalue() == ""
    else:
        assert attempts == [(2025, "Melbourne")]
        assert (
            "radio corpus unavailable (OSError: fixture unavailable) "
            "— falling back to synthetic --radio-every"
        ) in console.file.getvalue()


@pytest.mark.parametrize("cadence", [0, -2])
def test_nonpositive_cadence_emits_nothing(args, console, cadence):
    args.no_real_radios = True
    args.radio_every = cadence
    session = radio.RadioSession(args, pd.DataFrame(), console)
    lap = _lap(session, 6)
    assert lap.radio_msgs == lap.rcm_events == []


def test_reads_cached_transcript_through_real_corpus_loader(monkeypatch, tmp_path, args, console):
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)
    slug = radio_runner.resolve_gp_slug(args.gp_name)
    corpus_dir = tmp_path / "processed" / "race_radios" / "2025" / slug
    corpus_dir.mkdir(parents=True)
    audio_path = "driver_4/radio.mp3"
    pd.DataFrame([{"lap_number": 5, "driver_number": 4, "audio_path": audio_path}]).to_parquet(
        corpus_dir / "radios.parquet"
    )
    pd.DataFrame().to_parquet(corpus_dir / "rcm.parquet")
    cache = tmp_path / "processed" / "radio_nlp" / "2025" / slug / "transcripts.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(
        json.dumps({audio_path: {"text": "Copy that.", "duration_s": 1.0, "model": "base"}}),
        encoding="utf-8",
    )
    laps_df = pd.DataFrame([{"GP_Name": "Melbourne", "DriverNumber": 4, "Driver": "NOR"}])
    session = radio.RadioSession(args, laps_df, console)

    assert session.corpus_counts == (1, 0)
    assert _lap(session, 5).radio_msgs == [
        {"driver": "NOR", "lap": 5, "text": "Copy that.", "timestamp": None}
    ]
    assert _lap(session, 6).radio_msgs == []


def test_quiet_lap_keeps_bounded_corpus_history_after_seek(monkeypatch, tmp_path, args, console):
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)
    folder = tmp_path / "processed/race_radios/2025/australia"
    folder.mkdir(parents=True)
    start = pd.Timestamp("2025-03-16T04:00:00Z")
    laps = pd.DataFrame(
        {
            "LapNumber": [1, 2, 3, 4],
            "LapStartDate": pd.date_range(start, periods=4, freq="min"),
            "LapStartTime": pd.to_timedelta([0, 1, 2, 3], unit="min"),
            "Time": pd.to_timedelta([1, 2, 3, 4], unit="min"),
        }
    )
    pd.DataFrame(
        {
            "lap_number": [2, 3],
            "date": start + pd.to_timedelta([119, 181], unit="s"),
            "message": ["YELLOW FLAG SECTOR 2", "YELLOW FLAG SECTOR 3"],
            "flag": ["YELLOW", "YELLOW"],
            "scope": ["Sector", "Sector"],
        }
    ).to_parquet(folder / "rcm.parquet")
    session = radio.RadioSession(args, laps, console)

    later = _lap(session, 4).rcm_events
    assert [row["message"] for row in later] == ["YELLOW FLAG SECTOR 3"]

    quiet = _lap(session, 3).rcm_events
    assert quiet == []
    assert [(row["message"], row["available_lap"]) for row in quiet.history] == [
        ("YELLOW FLAG SECTOR 2", 2)
    ]
    assert _lap(radio.RadioSession(args, laps, console), 3).rcm_events.history == quiet.history
    assert _lap(session, 1).rcm_events == []

    args.no_real_radios = True
    empty = _lap(radio.RadioSession(args, laps, console), 3).rcm_events
    assert empty == []
    assert not getattr(empty, "history", ())


def test_missing_tables_allow_synthetic_radio(monkeypatch, tmp_path, args, console):
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    monkeypatch.setattr(data_cache, "get_data_root", lambda: tmp_path)
    session = radio.RadioSession(args, pd.DataFrame(), console)
    assert session.corpus_counts is None
    assert _lap(session, 6).radio_msgs
    assert "radio corpus unavailable" in console.file.getvalue()
