"""Stint corrections enter decisions when the raw boundary becomes visible."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pandas as pd
import pytest

from src.f1_strat_manager import laps_augment


@pytest.fixture(scope="module")
def stint_race(tmp_path_factory):
    root = tmp_path_factory.mktemp("stint_race")
    raw = pd.DataFrame(
        {
            "Driver": "LEC",
            "LapNumber": range(1, 10),
            "Stint": [None, 1, 1, 1, 1, 2, 2, 2, 3],
            "TyreLife": [None, 1, 2, None, 4, 2, 3, 4, 1],
            "Compound": [None, *["MEDIUM"] * 4, *["HARD"] * 3, "SOFT"],
            "PitInTime": pd.to_timedelta(
                [None, None, 3, None, None, None, 7, None, None], unit="s"
            ),
            "Time": pd.to_timedelta(range(1, 10), unit="min"),
            "TrackStatus": "1",
        }
    )
    featured_columns = ["Driver", "LapNumber", *laps_augment.STINT_COLUMNS]
    featured = raw.loc[raw["LapNumber"].isin([2, 4, 5, 6, 8, 9]), featured_columns].assign(
        GP_Name="Miami", Year=2025, Team="Ferrari"
    )
    other_gp = featured.assign(GP_Name="Lusail", TyreLife=42)
    race_dir = root / "raw" / "2025" / "Miami_Gardens"
    race_dir.mkdir(parents=True)
    raw_path = race_dir / "laps.parquet"
    season = pd.concat([featured, other_gp], ignore_index=True)

    def augment(source):
        source.to_parquet(raw_path)
        return laps_augment.augment_featured_laps(season, 2025, data_root=root)

    return raw, augment


@pytest.fixture(scope="module")
def augmented_stint_race(stint_race):
    raw, augment = stint_race
    return augment(raw)


def test_stint_repair_matches_observed_prefix_after_later_seek(stint_race, monkeypatch):
    raw, augment = stint_race
    original = raw.copy(deep=True)
    before_boundary = augment(raw.loc[raw["LapNumber"] <= 5])
    first_boundary = augment(raw.loc[raw["LapNumber"] <= 6])
    full = augment(raw)
    retrospective = full.copy(deep=True)

    def restore_called(*args, **kwargs):
        pytest.fail("Decision dispatched a new raw stint repair")

    monkeypatch.setattr(laps_augment, "repair_tyre_stints", restore_called)

    def visible(frame, cutoff):
        return laps_augment.decision_laps_at(frame, cutoff).set_index(["GP_Name", "LapNumber"])

    early = visible(full, 5)
    pd.testing.assert_frame_equal(early, visible(before_boundary, 5))
    pd.testing.assert_frame_equal(early, visible(first_boundary, 5))
    assert pd.isna(early.loc[("Miami", 2), "TyreLife"])  # fabricated starting age
    assert pd.isna(early.loc[("Miami", 4), "TyreLife"])  # absent until evidence for a rebuild
    assert early.loc[("Miami", 5), "Compound"] == "MEDIUM"
    assert early.loc[("Lusail", 5), "TyreLife"] == 42

    later = visible(full, 8)
    assert later.loc[("Miami", 4), "TyreLife"] == 2  # used set observed at lap 6
    assert later.loc[("Miami", 5), "Compound"] == "HARD"
    assert later.loc[("Miami", 8), "Compound"] == "HARD"
    assert visible(full, 9).loc[("Miami", 8), "Compound"] == "SOFT"
    pd.testing.assert_frame_equal(visible(full, 5), early)
    pd.testing.assert_frame_equal(full, retrospective)
    pd.testing.assert_frame_equal(raw, original)


@pytest.mark.parametrize("profile", ["rich", "fast", "no-llm"])
@pytest.mark.parametrize("cutoff", [1, 5])
@pytest.mark.usefixtures("plan_agent_artifacts")
def test_stint_availability_before_profile_dispatch(
    augmented_stint_race, monkeypatch, profile, cutoff
):
    from src.strategy.inference import engine, no_llm

    state = SimpleNamespace(lap=cutoff, driver="LEC", rcm_events=[], total_laps=57)
    lap_state = {"session_meta": {"gp_name": "Miami_Gardens", "year": 2025, "total_laps": 57}}
    sentinel = object()

    def capture(race_state, prefix, context, *args, **kwargs):
        assert race_state is state
        assert context["session_meta"] == lap_state["session_meta"]
        assert prefix["LapNumber"].tolist() == ([] if cutoff == 1 else [2, 4, 5])
        if cutoff > 1:
            assert prefix["GP_Name"].unique().tolist() == ["Miami"]
            assert prefix.loc[prefix["LapNumber"] == 5, "Compound"].item() == "MEDIUM"
        return sentinel

    monkeypatch.setattr(engine, "provider_session", nullcontext)
    monkeypatch.setattr(engine, "_run_rich", capture)
    monkeypatch.setattr(no_llm, "run_no_llm_lap", capture)
    assert engine.run_lap(state, augmented_stint_race, lap_state, profile=profile) is sentinel


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_empty_stint_prefix_keeps_known_session_metadata(stint_race, monkeypatch):
    from src.agents.race_state_builder import UNKNOWN_TYRE_LIFE
    from src.strategy.inference import engine, no_llm

    raw, augment = stint_race
    laps = augment(raw).query('GP_Name == "Miami"').assign(Year=2024)
    state = SimpleNamespace(
        lap=1,
        driver="LEC",
        rcm_events=[],
        total_laps=57,
        position=5,
        compound="MEDIUM",
        tyre_life=UNKNOWN_TYRE_LIFE,
        air_temp=25,
        track_temp=30,
        rainfall=False,
    )

    def capture(race_state, prefix, context, *args):
        assert prefix.empty
        assert context["driver"]["tyre_life"] == race_state.tyre_life
        assert context["session_meta"]["gp_name"] == "Miami"
        assert context["session_meta"]["year"] == 2024
        assert context["session_meta"]["total_laps"] == 57
        return True

    monkeypatch.setattr(no_llm, "run_no_llm_lap", capture)
    assert engine.run_lap(state, laps, profile="no-llm") is True


def test_stint_windows_roundtrip_and_are_bound_to_the_source_year(stint_race, tmp_path):
    raw, augment = stint_race
    laps = augment(raw).query('GP_Name == "Miami"')
    path = tmp_path / "augmented.parquet"
    laps.to_parquet(path)
    restored = pd.read_parquet(path)

    before_boundary = laps_augment.decision_laps_at(restored, 5, year=2025)
    stale = laps_augment.decision_laps_at(restored.assign(Year=2024), 5, year=2024)
    assert before_boundary.loc[before_boundary.LapNumber.eq(5), "Compound"].item() == "MEDIUM"
    assert stale.loc[stale.LapNumber.eq(5), "Compound"].item() == "HARD"
