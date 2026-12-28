"""N28 tool parsing, live-driver guards and pit-duration features."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent.parent
_HAS_MODELS = (ROOT / "data" / "models" / "pit_prediction" / "model_config.json").exists()
_HAS_UNDERCUT_DATA = (
    ROOT / "data" / "processed" / "undercut_labeled" / "undercut_clean.parquet"
).exists()
_HAS_RAW_PITSTOPS = any((ROOT / "data" / "raw").glob("*/*/pitstops.parquet"))


def _one_row_laps_df(driver: str, lap_number: int) -> pd.DataFrame:
    """A single-row laps_df just complete enough for _build_pit_duration_features."""
    return pd.DataFrame(
        [
            {
                "Driver": driver,
                "LapNumber": lap_number,
                "TyreLife": 10.0,
                "Compound": "MEDIUM",
            }
        ]
    )


@pytest.fixture(scope="module")
def pit_config():
    if not (_HAS_MODELS and _HAS_UNDERCUT_DATA and _HAS_RAW_PITSTOPS):
        pytest.skip("requires local N15/N16 models, undercut labels and raw pit stops")

    from src.agents.pit_strategy_agent import PitAgentCFG

    return PitAgentCFG()


@pytest.fixture
def pit_agent(pit_config, monkeypatch):
    from src.agents import pit_strategy_agent as pit

    with monkeypatch.context() as patch:
        patch.setattr(pit, "PitAgentCFG", lambda: pit_config)
        return pit.PitStrategyAgent()


@pytest.mark.parametrize(
    "candidates", [("SAI", "HAM"), ("HAM", "SAI")], ids=["best-last", "best-first"]
)
def test_parse_tool_outputs_tracks_the_argmax_undercut_driver(candidates):
    from src.agents.pit_strategy_agent import _parse_tool_outputs

    scores = {"SAI": "0.310", "HAM": "0.680"}
    messages = [
        SimpleNamespace(content=f"candidate={driver} | P(undercut_success)={scores[driver]}")
        for driver in candidates
    ]

    parsed = _parse_tool_outputs(messages)

    assert parsed["undercut_target"] == "HAM"
    assert parsed["undercut_prob"] == pytest.approx(0.680)


def test_validate_undercut_target_drops_a_car_not_on_track(pit_agent):
    """Assembly must re-check liveness independently of score_undercut_tool's own guard.

    The two guards must not depend on each other to be correct (#432): even if a
    driver code slipped through parsing (a stale message format, a test double), the
    final PitStrategyOutput.undercut_target must not name a car that is not racing.
    """
    pit_agent._live_drivers = {"NOR", "HAM"}
    assert pit_agent._validate_undercut_target("HUL") is None
    assert pit_agent._validate_undercut_target("HAM") == "HAM"
    # Unknown liveness (None) must not reject everything either.
    pit_agent._live_drivers = None
    assert pit_agent._validate_undercut_target("HUL") == "HUL"


# ---------------------------------------------------------------------------
# #476 — the LLM-facing tools must refuse a driver who is not on track
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tool_name,extra_kwargs",
    [
        (
            "predict_pit_duration_tool",
            {"lap_number": 30, "compound": "MEDIUM", "compound_change": True, "under_sc": False},
        ),
        (
            "recommend_compound_tool",
            {"lap_number": 30, "current_compound": "MEDIUM"},
        ),
    ],
)
def test_tool_refuses_a_driver_not_on_track(pit_agent, tool_name, extra_kwargs):
    """Asking either LLM-facing tool about a car absent from the roster must refuse.

    Before #476 this would have gone straight into the feature builder and either
    crashed on missing lap data or, worse, quietly answered from stale data.
    """
    pit_agent.session_meta = {
        "gp_name": "Budapest",
        "year": 2024,
        "total_laps": 70,
        "team_lookup": {},
    }
    pit_agent._live_drivers = {"NOR", "HAM"}

    tool = next(t for t in pit_agent._tools if t.name == tool_name)
    result = tool.invoke({"driver": "ZZZ", **extra_kwargs})

    assert "REFUSED" in result
    assert "ZZZ" in result
    assert "NOR" in result or "HAM" in result  # the valid-drivers list names a real car


def test_a_live_driver_is_not_refused_by_the_guard(pit_agent):
    """The guard must not buy safety by refusing everyone — a real car must pass it."""
    pit_agent.laps_df = _one_row_laps_df("NOR", 30)
    pit_agent.session_meta = {
        "gp_name": "Budapest",
        "year": 2024,
        "total_laps": 70,
        "team_lookup": {"NOR": "McLaren"},
    }
    pit_agent._live_drivers = {"NOR", "HAM"}

    tool = next(t for t in pit_agent._tools if t.name == "predict_pit_duration_tool")
    result = tool.invoke(
        {
            "driver": "NOR",
            "lap_number": 30,
            "compound": "MEDIUM",
            "compound_change": False,
            "under_sc": False,
        }
    )

    assert result.startswith("physical_stop:")


def test_predict_pit_duration_tool_trusts_the_rcm_over_the_llm(pit_agent, monkeypatch):
    """An LLM-supplied under_sc that contradicts the confirmed RCM state is overridden.

    sc_currently_active is only ever set by _run_core, for the duration of one real
    invocation; setting it directly here stands in for that without needing an LLM
    run. _build_pit_duration_features is stubbed to CAPTURE the under_sc value the
    tool actually forwards, isolating the cross-check from the quantile models'
    sensitivity to that one feature (which is not itself under test here).
    """
    pit_agent.laps_df = _one_row_laps_df("NOR", 30)
    pit_agent.session_meta = {
        "gp_name": "Budapest",
        "year": 2024,
        "total_laps": 70,
        "team_lookup": {"NOR": "McLaren"},
    }
    pit_agent._live_drivers = {"NOR"}
    pit_agent.sc_currently_active = True  # RCM: the SC IS out right now

    captured: dict = {}

    def fake_build_features(driver, lap_number, compound, compound_change, under_sc):
        captured["under_sc"] = under_sc
        return pd.DataFrame([{col: 0 for col in pit_agent.cfg.pit_features}])

    monkeypatch.setattr(pit_agent, "_build_pit_duration_features", fake_build_features)

    tool = next(t for t in pit_agent._tools if t.name == "predict_pit_duration_tool")
    tool.invoke(
        # The LLM claims no SC (under_sc=False); the RCM's True must win instead.
        {
            "driver": "NOR",
            "lap_number": 30,
            "compound": "MEDIUM",
            "compound_change": False,
            "under_sc": False,
        }
    )

    assert captured["under_sc"] is True, "the RCM-confirmed value must override the LLM's guess"

    del pit_agent.sc_currently_active  # avoid leaking state into later tests


# ---------------------------------------------------------------------------
# #450 — tight_pit_box and team_year_median must be real lookups, not frozen constants
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "gp_name,expected",
    [
        ("Monaco", 1),
        ("Monaco Grand Prix", 1),  # the FastF1 full-event-name keyspace must resolve too
        ("Silverstone", 0),
    ],
)
def test_tight_pit_box_matches_n15s_trained_circuit_set(pit_agent, gp_name, expected):
    """Monaco (either keyspace) must flag tight_pit_box=1; Silverstone must not.

    N15 was trained with tight_pit_box = GP_Name.isin({"Monaco Grand Prix",
    "Singapore Grand Prix", "Hungarian Grand Prix"}) (N15_pit_duration.ipynb cell 4).
    Before #450 this feature was hardcoded to 0 for every circuit, every call.
    """
    pit_agent.laps_df = _one_row_laps_df("NOR", 20)
    pit_agent.session_meta = {
        "gp_name": gp_name,
        "year": 2024,
        "team_lookup": {"NOR": "McLaren"},
    }

    feat_df = pit_agent._build_pit_duration_features("NOR", 20, "MEDIUM", False, False)

    assert feat_df["tight_pit_box"].iloc[0] == expected


def test_team_year_median_is_aggregated_from_real_pit_data(pit_agent):
    """A known (team, year) combo must differ from the 2.8s constant fallback.

    Before #450, team_year_median was ALWAYS cfg.team_year_median_fallback (2.8s),
    for every team and every year — the aggregation in _load_team_year_medians must
    actually vary the feature with the input.
    """
    cfg = pit_agent.cfg
    ferrari_2024 = cfg.team_year_median.get(("Ferrari", 2024))
    assert ferrari_2024 is not None, "Ferrari raced in 2024; raw pit data must cover it"
    assert ferrari_2024 != pytest.approx(cfg.team_year_median_fallback)

    # The following season can use the completed 2024 median.
    assert cfg.team_year_median_for("Ferrari", 2025) == pytest.approx(ferrari_2024)
    # ...and still fall back cleanly for a combo with no raw data.
    assert cfg.team_year_median_for("NoSuchTeam", 1999) == pytest.approx(
        cfg.team_year_median_fallback
    )


# ---------------------------------------------------------------------------
# #465 (F6) — a missing position must propagate as None, not the searchable P20
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("driver_state", "rival_position", "expected_rival"),
    [
        pytest.param({"compound": "MEDIUM"}, 19, "no rival in range", id="missing-position"),
        pytest.param({"compound": "MEDIUM", "position": 5}, 4, "HAM", id="known-position"),
    ],
)
def test_run_from_state_selects_a_rival_only_for_known_position(
    pit_agent, monkeypatch, driver_state, rival_position, expected_rival
):
    from langchain_core.messages import AIMessage

    from src.agents.pit_strategy_agent import PitStrategyOutput

    def invoke(payload):
        prompt = payload["messages"][0].content
        race_data = json.loads(prompt.rsplit("\n", 1)[-1])
        assert race_data["rival_ahead"] == expected_rival
        return {"messages": [AIMessage(content="ACTION: PIT_NOW\nCOMPOUND: HARD")]}

    monkeypatch.setattr(pit_agent, "get_react_agent", lambda: SimpleNamespace(invoke=invoke))
    # Keep positional evidence in lap_state so the frame cannot supply a fallback rival.
    laps = pd.DataFrame([{"Driver": "NOR", "LapNumber": 30, "Position": None}])
    lap_state = {
        "driver": driver_state,
        "session_meta": {
            "driver": "NOR",
            "gp_name": "Budapest",
            "total_laps": 70,
            "year": 2024,
            "team": "McLaren",
        },
        "lap_number": 30,
        "rivals": [{"driver": "HAM", "position": rival_position, "team": "Mercedes"}],
    }

    result = pit_agent.run_from_state(lap_state, laps)

    assert isinstance(result, PitStrategyOutput)
    assert result.action == "PIT_NOW"
    assert result.recommended_lap == 30
    assert result.compound_recommendation == "HARD"
