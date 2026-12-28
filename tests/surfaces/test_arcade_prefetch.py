"""`f1-prefetch` fills the replay cache without rebuilding what is already there.

The loop reports existing files as unchecked. `--force` sends them through
normal preparation and `--refresh` requests a new build. Each round is
reported separately and the exit code reflects the verified outcomes.

The cache and radio cases run preparation against temporary files and
substitute only the unavailable data sources or the costly telemetry I/O.
"""

from __future__ import annotations

import io
import pickle
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import huggingface_hub
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.arcade import data
from src.arcade import prefetch as prefetch_module
from src.arcade.config import get_gp_names
from src.arcade.data import SessionData, SessionLoader
from src.arcade.prefetch import (
    Outcome,
    exit_code,
    main,
    parse_rounds,
    prefetch,
)
from src.arcade.prepare import STAGE_TELEMETRY, PrepareProgress, RaceDataUnavailable

YEAR = 2025


class _FakePrepare:
    """Stands in for `prepare_race`: records each call and raises where told to.

    It reports one stage through `on_progress` the way the real one does, so
    the printed progress can be asserted rather than eyeballed.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.raising: dict[int, Exception] = {}

    def __call__(
        self,
        year,
        round_,
        gp_name,
        *,
        strategy_enabled,
        with_radio,
        on_progress=None,
        refresh=False,
        loader=None,
    ):
        self.calls.append(
            {
                "year": year,
                "round": round_,
                "gp": gp_name,
                "strategy_enabled": strategy_enabled,
                "with_radio": with_radio,
            }
        )
        if on_progress is not None:
            on_progress(
                PrepareProgress(
                    stage=STAGE_TELEMETRY, index=1, total=1, started_at=time.monotonic()
                )
            )
        if round_ in self.raising:
            raise self.raising[round_]
        session = SessionData()
        session.tyre_windows_verified = True
        return session

    @property
    def rounds(self) -> list[int]:
        return [call["round"] for call in self.calls]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakePrepare:
    """Patch `prepare_race` where `prefetch` looks it up."""
    stub = _FakePrepare()
    monkeypatch.setattr(prefetch_module, "prepare_race", stub)
    return stub


def _cache(tmp_path: Path, round_: int) -> Path:
    """Put a corrupt file in the loader's replay slot."""
    path = SessionLoader(cache_dir=tmp_path)._cache_path(YEAR, round_)
    path.write_bytes(b"not a pickle")
    return path


def _run(tmp_path: Path, rounds: list[int], **flags) -> tuple[Counter, str]:
    """`prefetch` against a temporary cache, returning the counts and what it printed."""
    options = {"with_radio": False, "force": False, **flags}
    out = io.StringIO()
    counts = prefetch(YEAR, rounds, cache_dir=tmp_path, out=out, **options)
    return counts, out.getvalue()


# ── The rounds spec ───────────────────────────────────────────────────────────


def test_rounds_accept_commas_and_ranges() -> None:
    assert parse_rounds("1,3,5-8") == [1, 3, 5, 6, 7, 8]


def test_rounds_come_back_sorted_and_deduplicated() -> None:
    """The order typed is not the order run, and a round named twice runs once."""
    assert parse_rounds("8, 3-4, 1, 3") == [1, 3, 4, 8]


@pytest.mark.parametrize("spec", ["", "a", "1,,3", "0", "8-5", "-3", "5-", "1-2-3", "1.5"])
def test_rounds_reject_nonsense(spec: str) -> None:
    """A typo has to die here, not after the first six-minute build."""
    with pytest.raises(ValueError):
        parse_rounds(spec)


# ── The skip ──────────────────────────────────────────────────────────────────


def test_a_cached_race_is_skipped_without_loading_it(
    fake: _FakePrepare, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pickle is on disk, so nothing may spend 5 s and 380 MB finding that out.

    The file is put where the loader's own path rule says, so a check that
    built its own name would look somewhere else and go on to prepare.
    """
    path = _cache(tmp_path, 1)
    original = path.read_bytes()

    def forbid_read(*args: object) -> None:
        pytest.fail("The path-only skip tried to deserialize a replay")

    monkeypatch.setattr(SessionLoader, "_read_cache", forbid_read)
    counts, text = _run(tmp_path, [1])
    assert fake.calls == []
    assert counts == Counter({Outcome.SKIPPED: 1})
    assert "unchecked (skipped)" in text
    assert path.read_bytes() == original


def test_force_prepares_a_cached_race_anyway(fake: _FakePrepare, tmp_path: Path) -> None:
    """`--force` submits even an existing replay to normal preparation."""
    _cache(tmp_path, 1)
    counts, _ = _run(tmp_path, [1], force=True)
    assert fake.rounds == [1]
    assert counts == Counter({Outcome.PREPARED: 1})


def test_an_uncached_race_is_prepared(fake: _FakePrepare, tmp_path: Path) -> None:
    counts, _ = _run(tmp_path, [2])
    assert fake.rounds == [2]
    assert counts == Counter({Outcome.PREPARED: 1})


@pytest.fixture
def isolated_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use private replay and raw-data roots while running real preparation."""
    assets = tmp_path / "assets"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(assets))
    monkeypatch.setenv("F1_STRAT_OFFLINE", "1")
    race_dir = assets / "raw" / "2025" / "Melbourne"
    race_dir.mkdir(parents=True)
    laps = pa.table({"Driver": ["NOR"], "Compound": ["MEDIUM"]})
    pq.write_table(laps, race_dir / "laps.parquet")
    replay_dir = tmp_path / "replays"
    replay_dir.mkdir()

    def forbid_default_loader() -> None:
        pytest.fail("Preparation tried to use the default user replay cache")

    monkeypatch.setattr(data, "SessionLoader", forbid_default_loader)
    monkeypatch.setattr(data, "_enable_fastf1_cache", lambda: None)
    return replay_dir


@pytest.mark.parametrize(
    ("flags", "outcome"),
    [
        ({"force": True}, Outcome.UNVERIFIED),
        ({"refresh": True}, Outcome.FAILED),
        ({"force": True, "refresh": True}, Outcome.FAILED),
    ],
    ids=["force-reuses-legacy", "refresh-rebuilds", "refresh-takes-precedence"],
)
def test_prefetch_validates_or_refreshes_the_selected_cache(
    isolated_replay: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: dict[str, bool],
    outcome: Outcome,
) -> None:
    path = SessionLoader(cache_dir=isolated_replay)._cache_path(YEAR, 1)
    source = SessionData(
        year=YEAR, location="Melbourne", compound_windows={"NOR": [(1.0, 2.0, "MEDIUM")]}
    )
    vars(source).pop("round_number", None)
    original = pickle.dumps(source)
    path.write_bytes(original)

    def fail_source(year: int, round_: int, session: str) -> None:
        assert (year, round_, session) == (YEAR, 1, "R")
        raise ConnectionError("FastF1 offline")

    monkeypatch.setattr(data.fastf1, "get_session", fail_source)
    counts, output = _run(isolated_replay, [1], **flags)

    assert counts == Counter({outcome: 1})
    expected_text = "  unverified replay in " if outcome is Outcome.UNVERIFIED else "FastF1 offline"
    assert expected_text in output
    assert exit_code(counts) == (1 if outcome is Outcome.FAILED else 0)
    assert path.read_bytes() == original


@pytest.mark.parametrize("with_timing", [False, True], ids=["unverified", "verified"])
def test_force_mixed_exit_depends_on_legacy_timing_evidence(
    isolated_replay: Path, monkeypatch: pytest.MonkeyPatch, with_timing: bool
) -> None:
    loader = SessionLoader(cache_dir=isolated_replay)
    path = loader._cache_path(YEAR, 1)
    windows = {"NOR": [(1.0, 2.0, "MEDIUM")]}
    legacy = SessionData(year=YEAR, location="Melbourne", compound_windows=windows)
    vars(legacy).pop("round_number", None)
    original = pickle.dumps(legacy)
    path.write_bytes(original)
    raw_dir = isolated_replay.parent / "assets" / "raw" / str(YEAR)
    (raw_dir / "Shanghai").mkdir()
    pq.write_table(pa.table({"Driver": ["NOR"]}), raw_dir / "Shanghai" / "laps.parquet")
    if with_timing:
        pd.DataFrame(
            {
                "Driver": ["NOR"],
                "Compound": ["MEDIUM"],
                "LapStartTime": pd.to_timedelta([1], unit="s"),
                "Time": pd.to_timedelta([2], unit="s"),
                "FastF1Generated": [False],
            }
        ).to_parquet(raw_dir / "Melbourne" / "laps.parquet")

    def fail_source(year: int, round_: int, session: str) -> None:
        assert (year, round_, session) == (YEAR, 2, "R")
        raise ConnectionError("FastF1 offline")

    monkeypatch.setattr(data.fastf1, "get_session", fail_source)
    assert loader.load(YEAR, 1, "Melbourne").compound_windows == windows

    counts, output = _run(isolated_replay, [1, 2], force=True)
    expected = Outcome.PREPARED if with_timing else Outcome.UNVERIFIED
    assert counts == Counter({expected: 1, Outcome.FAILED: 1})
    assert f"  {expected.value} in " in output
    assert "ConnectionError: FastF1 offline" in output
    assert exit_code(counts) == (0 if with_timing else 1)
    assert path.read_bytes() == original


def test_force_attempts_to_rebuild_a_rejected_cache(
    isolated_replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _cache(isolated_replay, 1)
    original = path.read_bytes()

    def fail_source(*args: object) -> None:
        raise ConnectionError("FastF1 offline")

    monkeypatch.setattr(data.fastf1, "get_session", fail_source)
    counts, output = _run(isolated_replay, [1], force=True)

    assert counts == Counter({Outcome.FAILED: 1})
    assert "FastF1 offline" in output
    assert path.read_bytes() == original


# ── One round's failure does not end the run ──────────────────────────────────


def test_an_unavailable_race_does_not_stop_the_next(fake: _FakePrepare, tmp_path: Path) -> None:
    """The dataset having nothing for a round is an answer, counted and moved past."""
    fake.raising[2] = RaceDataUnavailable("No data published for Shanghai 2025.")
    counts, text = _run(tmp_path, [2, 3])
    assert fake.rounds == [2, 3]
    assert counts == Counter({Outcome.UNAVAILABLE: 1, Outcome.PREPARED: 1})
    assert "No data published for Shanghai" in text


def test_a_genuine_failure_does_not_stop_the_next_either(
    fake: _FakePrepare, tmp_path: Path
) -> None:
    """A dropped connection on round 2 of 24 must not cost the other 22."""
    fake.raising[2] = ConnectionError("dropped")
    counts, text = _run(tmp_path, [2, 3])
    assert fake.rounds == [2, 3]
    assert counts == Counter({Outcome.FAILED: 1, Outcome.PREPARED: 1})
    assert "ConnectionError: dropped" in text


# ── What reaches the call ─────────────────────────────────────────────────────


def test_with_radio_prefetches_audio_without_strategy_assets(
    fake: _FakePrepare, tmp_path: Path
) -> None:
    """Prefetch can add radio without installing the strategy models."""
    _run(tmp_path, [2])
    _run(tmp_path, [2], with_radio=True)
    assert [call["strategy_enabled"] for call in fake.calls] == [False, False]
    assert [call["with_radio"] for call in fake.calls] == [False, True]


@pytest.mark.parametrize("download_audio", [False, True])
def test_with_radio_reports_a_download_error_as_failed(
    tmp_path, monkeypatch, download_audio
) -> None:
    data_root = tmp_path / "assets"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_TRANSCRIPTS_ROOT", raising=False)
    race_dir = data_root / "raw" / "2025" / "Melbourne"
    race_dir.mkdir(parents=True)
    (race_dir / "laps.parquet").write_bytes(b"laps")
    telemetry_loaded = []
    expected_pattern = "data/processed/race_radios/2025/australia/**"
    if download_audio:
        tables = data_root / "processed" / "race_radios" / "2025" / "australia"
        tables.mkdir(parents=True)
        radios = pa.table({"audio_path": ["2025/australia/driver_4/test.mp3"]})
        pq.write_table(radios, tables / "radios.parquet")
        pq.write_table(pa.table({"message": ["green flag"]}), tables / "rcm.parquet")
        expected_pattern = "data/raw/radio_audio/2025/australia/driver_4/test.mp3"

    def download(*, allow_patterns, **kwargs):
        assert allow_patterns == [expected_pattern]
        raise OSError("radio download failed")

    def load(self, year, round_, gp_name, **kwargs):
        telemetry_loaded.append(gp_name)
        return SimpleNamespace(location=gp_name, frames_by_driver={}, total_frames=0)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)
    monkeypatch.setattr(SessionLoader, "load", load)

    counts, output = _run(tmp_path, [1], with_radio=True)

    assert counts == Counter({Outcome.FAILED: 1})
    assert exit_code(counts) == 1
    assert "OSError: radio download failed" in output
    assert not telemetry_loaded


def test_the_round_is_named_from_the_calendar(fake: _FakePrepare, tmp_path: Path) -> None:
    """Same resolver as the menu, so the two can only fetch the same race for a round."""
    _run(tmp_path, [3])
    assert fake.calls[0]["gp"] == get_gp_names(YEAR)[3]
    assert fake.calls[0]["year"] == YEAR


# ── What a person watching the terminal reads ─────────────────────────────────


def test_the_race_the_stage_and_its_duration_are_printed(
    fake: _FakePrepare, tmp_path: Path
) -> None:
    _, text = _run(tmp_path, [2])
    lines = text.splitlines()
    assert lines[0].startswith("[1/1] 2025 R02 ")
    assert any(line.startswith(f"  {STAGE_TELEMETRY}  (1/1)") for line in lines)
    assert any(line.startswith(f"  {STAGE_TELEMETRY}: ") and line.endswith("s") for line in lines)
    assert any(line.startswith("  verified replay in ") for line in lines)


def test_the_summary_counts_every_outcome(fake: _FakePrepare, tmp_path: Path) -> None:
    _cache(tmp_path, 1)
    fake.raising[2] = RaceDataUnavailable("nothing")
    fake.raising[4] = RuntimeError("boom")
    _, text = _run(tmp_path, [1, 2, 3, 4])
    summary = text.splitlines()[-1]
    for tally in ("1 verified", "1 unchecked", "1 unavailable", "1 failed"):
        assert tally in summary


# ── The exit code ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("prepared", "skipped", "unavailable", "failed", "expected"),
    [
        (0, 0, 0, 0, 0),
        (1, 0, 0, 5, 0),
        (0, 1, 0, 0, 0),
        (0, 1, 0, 5, 1),
        (0, 0, 5, 0, 0),
        (0, 0, 0, 1, 1),
        (0, 0, 3, 2, 1),
    ],
)
def test_the_exit_code_is_nonzero_only_when_nothing_was_achieved_and_something_broke(
    prepared: int, skipped: int, unavailable: int, failed: int, expected: int
) -> None:
    counts = Counter(
        {
            Outcome.PREPARED: prepared,
            Outcome.SKIPPED: skipped,
            Outcome.UNAVAILABLE: unavailable,
            Outcome.FAILED: failed,
        }
    )
    assert exit_code(counts) == expected


# ── The entry point ───────────────────────────────────────────────────────────


class _FakePrefetch:
    """Records what `main` hands to the loop, so every flag is seen to arrive."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, year, rounds, *, with_radio, force, refresh=False, **_):
        self.calls.append(
            {
                "year": year,
                "rounds": list(rounds),
                "with_radio": with_radio,
                "force": force,
                "refresh": refresh,
            }
        )
        return Counter()


@pytest.fixture
def loop(monkeypatch: pytest.MonkeyPatch) -> _FakePrefetch:
    stub = _FakePrefetch()
    monkeypatch.setattr(prefetch_module, "prefetch", stub)
    return stub


def test_every_flag_reaches_the_loop(loop: _FakePrefetch) -> None:
    main(["--year", "2025", "--rounds", "1,3", "--with-radio", "--force", "--refresh"])
    assert loop.calls == [
        {"year": 2025, "rounds": [1, 3], "with_radio": True, "force": True, "refresh": True}
    ]


def test_no_rounds_means_the_whole_calendar(loop: _FakePrefetch) -> None:
    main(["--year", "2025"])
    assert loop.calls[0]["rounds"] == sorted(get_gp_names(2025))
    assert loop.calls[0] == {
        "year": 2025,
        "rounds": loop.calls[0]["rounds"],
        "with_radio": False,
        "force": False,
        "refresh": False,
    }


def test_a_round_off_the_calendar_is_refused_before_anything_runs(loop: _FakePrefetch) -> None:
    """`--rounds 1,30` must not build round 1 for six minutes and then discover 30."""
    with pytest.raises(SystemExit) as exit_info:
        main(["--year", "2025", "--rounds", "1,30"])
    assert exit_info.value.code == 2
    assert loop.calls == []


def test_a_bad_spec_is_refused_with_its_reason(
    loop: _FakePrefetch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--year", "2025", "--rounds", "8-5"])
    assert exit_info.value.code == 2
    assert "ranges ascend" in capsys.readouterr().err
    assert loop.calls == []


def test_main_returns_the_exit_code_rather_than_raising_it(
    loop: _FakePrefetch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One path for the console script and the tests: the code comes back as a value."""
    monkeypatch.setattr(prefetch_module, "exit_code", lambda counts: 7)
    assert main(["--year", "2025", "--rounds", "1"]) == 7
