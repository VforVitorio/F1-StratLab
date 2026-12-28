"""Disambiguate the radio corpus for countries with multiple Grands Prix."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.data_extraction.openf1.radio_dataset_builder import RadioDatasetBuilder

ROOT = Path(__file__).resolve().parents[2]
CORPUS_ROOT = ROOT / "data" / "processed" / "race_radios" / "2025"
RAW_ROOT = ROOT / "data" / "raw" / "2025"

# Corpus slug -> the raw folder whose race it must describe. Only the multi-race
# countries are listed: they are the ones the country-keyed fetch could confuse.
_MULTI_RACE_COUNTRIES = {
    "italy_imola": "Imola",
    "italy_monza": "Monza",
    "united_states_miami": "Miami_Gardens",
    "united_states_austin": "Austin",
    "united_states_las_vegas": "Las_Vegas",
}

_ITALY_SESSIONS = [
    {"session_name": "Race", "circuit_short_name": "Imola", "session_key": 9987},
    {"session_name": "Race", "circuit_short_name": "Monza", "session_key": 9999},
]


@pytest.mark.parametrize(("circuit", "expected"), [("Imola", 9987), ("Monza", 9999)])
def test_a_named_circuit_picks_its_own_session(circuit, expected):
    picked = RadioDatasetBuilder._disambiguate_by_circuit(_ITALY_SESSIONS, 2025, "Italy", circuit)
    assert picked["session_key"] == expected


def test_an_ambiguous_country_raises_rather_than_guessing():
    """Silently picking one is what shipped three races with another race's corpus."""
    with pytest.raises(ValueError, match="Race sessions"):
        RadioDatasetBuilder._disambiguate_by_circuit(_ITALY_SESSIONS, 2025, "Italy", None)


def test_a_circuit_the_country_does_not_hold_raises():
    with pytest.raises(ValueError, match="No Race session at circuit"):
        RadioDatasetBuilder._disambiguate_by_circuit(_ITALY_SESSIONS, 2025, "Italy", "Interlagos")


def test_a_single_race_country_needs_no_disambiguator():
    """Every other country must keep working without the new argument."""
    only = [{"session_name": "Race", "circuit_short_name": "Lusail", "session_key": 9850}]
    assert (
        RadioDatasetBuilder._disambiguate_by_circuit(only, 2025, "Qatar", None)["session_key"]
        == 9850
    )


@pytest.mark.skipif(
    not CORPUS_ROOT.is_dir() or not RAW_ROOT.is_dir(),
    reason="data/processed/race_radios or data/raw absent (CI runner without the HF dataset)",
)
@pytest.mark.parametrize("slug,raw_folder", sorted(_MULTI_RACE_COUNTRIES.items()))
def test_each_corpus_describes_the_race_it_is_filed_under(slug: str, raw_folder: str):
    rcm_path = CORPUS_ROOT / slug / "rcm.parquet"
    laps_path = RAW_ROOT / raw_folder / "laps.parquet"
    if not rcm_path.exists() or not laps_path.exists():
        pytest.skip(f"{slug} or {raw_folder} not present in this checkout")

    corpus = pd.read_parquet(rcm_path)
    if "total_laps" not in corpus.columns or corpus.empty:
        pytest.skip(f"{slug} carries no total_laps to check")

    corpus_laps = sorted({int(v) for v in corpus["total_laps"].dropna()})
    race_laps = int(pd.read_parquet(laps_path)["LapNumber"].max())

    assert corpus_laps == [race_laps], (
        f"{slug} carries total_laps={corpus_laps} but {raw_folder} ran {race_laps} laps: "
        "this corpus is another race's (#825)"
    )
