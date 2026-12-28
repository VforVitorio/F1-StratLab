"""Carry N26 cumulative degradation and referenced wear from tool to output."""

from __future__ import annotations

from itertools import islice
from pathlib import Path

import pandas as pd
import pytest

from tests.conftest import HAS_TIRE_MODELS as _HAS_MODELS

ROOT = Path(__file__).parent.parent.parent
RACE_DIR = ROOT / "data" / "raw" / "2025" / "Lusail"
FEATURED = ROOT / "data" / "processed" / "laps_featured_2025.parquet"
_HAS_DATA = (RACE_DIR / "laps.parquet").exists() and FEATURED.exists()


def _scoped_lusail_lap_30():
    """Build the same GP-scoped frame that the engine passes to N26."""
    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.engine import _scope_laps_to_gp

    replay = RaceReplayEngine(RACE_DIR, driver_code="NOR", team="McLaren", interval_seconds=0.0)
    lap_state = next(islice(replay.replay(), 29, 30))  # 0-indexed 29 -> lap 30
    laps = augment_featured_laps(pd.read_parquet(FEATURED), 2025)
    return lap_state, _scope_laps_to_gp(laps, lap_state)


class _FakeToolMessage:
    """Minimal stand-in for a LangChain ToolMessage — only ``.content`` is read."""

    def __init__(self, content: str) -> None:
        self.content = content


# ---------------------------------------------------------------------------
# The parser — no model weights needed, so CI actually runs these
# ---------------------------------------------------------------------------


def test_the_parser_module_stays_a_leaf():
    """Check imports in a fresh process before pytest loads the numerical stack."""
    import subprocess
    import sys

    probe = (
        "import sys; import src.agents.tire_parsing; "
        "heavy = [m for m in ('torch', 'pandas', 'numpy') if m in sys.modules]; "
        "print(','.join(heavy))"
    )
    out = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
        timeout=15,
    )

    assert out.stdout.strip() == "", f"tire_parsing pulled in heavy deps: {out.stdout.strip()}"


@pytest.mark.parametrize("printed", ["-1.200", "0.000", "2.345"])
def test_the_parser_captures_the_cumulative_prediction(printed):
    """Including a negative one: a set faster than its fresh baseline is real early."""
    from src.agents.tire_parsing import parse_tool_outputs

    message = _FakeToolMessage(
        "Driver NOR | Compound C2 | TyreLife 12\n"
        f"Cumulative degradation: {printed} s | Degradation rate: -0.05 s/lap"
    )

    parsed = parse_tool_outputs([message])
    assert parsed["cum_deg"] == float(printed)
    assert "fresh_ref" not in parsed


def test_an_absent_line_writes_no_key_at_all():
    """The parser's contract: a key exists only when its regex matched."""
    from src.agents.tire_parsing import parse_tool_outputs

    message = _FakeToolMessage(
        "Laps to cliff — P10: 3.0 | P50: 5.0 | P90: 7.0\n"
        "Degradation rate: 0.0400 s/lap | MC std: 0.1 s | Calibrated sigma: 0.2 s"
    )

    assert "cum_deg" not in parse_tool_outputs([message])


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="TireOutput lives in tire_agent, whose import builds TireAgentConfig() and "
    "reads data/models/tire_degradation/ (HF, not git)",
)
def test_the_field_defaults_to_none_and_never_to_zero():
    from src.agents.tire_agent import TireOutput

    stub = TireOutput(
        compound="C2",
        current_tyre_life=10,
        deg_rate=0.03,
        laps_to_cliff_p10=20.0,
        laps_to_cliff_p50=30.0,
        laps_to_cliff_p90=40.0,
    )

    assert stub.cumulative_deg_s is None


# ---------------------------------------------------------------------------
# The production seam — needs the weights the prediction comes from
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not (_HAS_MODELS and _HAS_DATA),
    reason="needs local tyre models, Lusail 2025 replay and featured laps",
)
def test_a_real_lap_carries_the_prediction_end_to_end():
    from src.agents.tire_agent import CFG
    from src.strategy.inference.no_llm import _tire_no_llm

    lap_state, laps = _scoped_lusail_lap_30()
    tire_out = _tire_no_llm(lap_state, laps)

    assert tire_out.cumulative_deg_s is not None
    assert -5.0 < tire_out.cumulative_deg_s < 5.0
    assert tire_out.current_tyre_life > CFG.fresh_reference_tyre_life
    assert tire_out.deg_cost_s is not None
    # A reference built from the full stint would equal the prediction.
    assert tire_out.deg_cost_s != 0.0
    assert tire_out.cumulative_deg_s < tire_out.deg_cost_s
    assert 0.0 <= tire_out.deg_cost_s < 1.0


@pytest.mark.usefixtures("plan_agent_artifacts")
def test_the_prompt_shows_the_wear_and_says_unknown_when_it_is_missing():
    from dataclasses import replace

    from src.agents.strategy_orchestrator import _build_tire_block
    from src.agents.tire_agent import TireOutput

    output = TireOutput(
        compound="C2",
        current_tyre_life=10,
        deg_rate=0.03,
        laps_to_cliff_p10=20.0,
        laps_to_cliff_p50=30.0,
        laps_to_cliff_p90=40.0,
        cumulative_deg_s=-0.308,
    )

    assert "wear=-0.308s/lap vs fresh" in _build_tire_block(output)
    assert "wear=+0.000s/lap vs fresh" in _build_tire_block(replace(output, cumulative_deg_s=0.0))
    assert "wear=unknown" in _build_tire_block(replace(output, cumulative_deg_s=None))


def test_the_parser_captures_the_fresh_reference_including_a_negative_one():
    """The reference is itself measured against N04's slow baseline, so it is
    routinely negative — the same reason the other patterns carry `-?`."""
    from src.agents.tire_parsing import parse_tool_outputs

    message = _FakeToolMessage(
        "Driver NOR | Compound C2 | TyreLife 18\n"
        "Cumulative degradation: 0.412 s | Degradation rate: 0.02 s/lap"
        " | Fresh reference: -0.308 s"
    )

    parsed = parse_tool_outputs([message])

    assert parsed["fresh_ref"] == -0.308
    assert parsed["cum_deg"] == 0.412


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="_referenced_wear reads the measured bounds off TireAgentConfig, whose "
    "construction needs data/models/tire_degradation/ (HF, not git)",
)
class TestReferencedWear:
    """The arithmetic that turns two model readings into one charge."""

    def test_a_set_at_its_own_fresh_pace_costs_exactly_zero(self):
        """The reference IS the current prediction on a stint's first laps, so the
        wear is 0.0 — correct, and pinned so nobody "fixes" it into a fallback."""
        from src.agents.tire_agent import _referenced_wear

        assert _referenced_wear({"cum_deg": -0.308, "fresh_ref": -0.308}) == 0.0

    def test_a_missing_half_is_none_and_never_zero(self):
        """Zero is a legitimate reading of this field — see the test above — so it
        cannot double as the sentinel. This is the collision #436 fixed for the
        cliff, where a parse miss became a confident call to box."""
        from src.agents.tire_agent import _referenced_wear

        assert _referenced_wear({"cum_deg": 0.412}) is None
        assert _referenced_wear({"fresh_ref": -0.308}) is None
        assert _referenced_wear({}) is None

    def test_the_baseline_cancels_rather_than_being_approximated(self):
        """Both readings carry the same per-stint offset, so it subtracts out
        exactly. Shift both by a 30 s Safety-Car baseline and the cost is unmoved."""
        from src.agents.tire_agent import _referenced_wear

        normal = _referenced_wear({"cum_deg": 0.412, "fresh_ref": -0.308})
        shifted = _referenced_wear({"cum_deg": -29.588, "fresh_ref": -30.308})

        assert normal == shifted == 0.72

    def test_the_tail_is_bounded_by_the_measured_percentiles(self):
        """The raw quantity reaches +-15 s/lap because a few stints have an out-lap
        or a Safety Car as their N04 baseline, and one of those reaching the scorer
        prices a single lap like ten positions."""
        from src.agents.tire_agent import CFG, _referenced_wear

        assert _referenced_wear({"cum_deg": 60.0, "fresh_ref": 0.0}) == CFG.deg_cost_ceiling_s
        assert _referenced_wear({"cum_deg": -60.0, "fresh_ref": 0.0}) == CFG.deg_cost_floor_s

    def test_the_bound_does_not_clip_a_genuinely_worn_tyre(self):
        """The measured median at 20-25 laps of tyre life is 1.03 s/lap, which is
        already above CLIFF_LOSS. A bound set there would delete the signal instead
        of the outliers, so this pins that the real range survives."""
        from src.agents.tire_agent import _referenced_wear

        assert _referenced_wear({"cum_deg": 1.03, "fresh_ref": 0.0}) == 1.03
        assert _referenced_wear({"cum_deg": 2.5, "fresh_ref": 0.0}) == 2.5


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="_reject_contaminated_laps is logically pure, but it lives in tire_agent, "
    "whose import builds TireAgentConfig() and reads data/models/tire_degradation/ "
    "(HF, not git) -- the same constraint TestReferencedWear is already under.",
)
class TestRejectContaminatedLaps:
    """The gate's threshold logic -- no model weights needed to EVALUATE it, but the
    import that defines it needs them regardless (see the skip reason)."""

    def test_a_lap_exactly_at_the_threshold_survives(self):
        """The gate is <=, not <, so the boundary itself is not rejected."""
        from src.agents.tire_agent import _reject_contaminated_laps

        # 80.0 * 1.10 and 88.0 are equal in binary float.
        laps = pd.DataFrame({"LapTime_s": [88.0]})

        kept = _reject_contaminated_laps(laps, fastest_lap_s=80.0, max_pct=1.10)

        assert len(kept) == 1

    def test_only_the_contaminated_rows_are_dropped_from_a_mixed_stint(self):
        laps = pd.DataFrame({"LapTime_s": [85.0, 150.0, 88.5], "TyreLife": [1.0, 2.0, 3.0]})
        from src.agents.tire_agent import _reject_contaminated_laps

        kept = _reject_contaminated_laps(laps, fastest_lap_s=85.0, max_pct=1.10)

        assert kept["TyreLife"].tolist() == [1.0, 3.0]


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="TireAgent() loads the compound bundles from data/models/tire_degradation/ (HF, not git)",
)
def test_a_stint_whose_only_candidate_lap_is_a_safety_car_lap_has_no_reference():
    """The agent-level wiring: every candidate rejected must return None, never
    fall back to the contaminated lap. A wrong reference is worse than none --
    the same doctrine ``_referenced_wear`` already applies to a missing half."""
    from src.agents.tire_agent import TireAgent

    agent = TireAgent()
    agent.laps_df = pd.DataFrame(
        {
            "Driver": ["NOR"],
            "Compound": ["MEDIUM"],
            "TyreLife": [2.0],
            "LapNumber": [36.0],
            "LapTime_s": [137.757],  # the measured Mexico City 2023 counter-example
        }
    )
    agent.session_meta = {"fastest_lap_s": 81.372}

    assert agent._fresh_reference("NOR", "C3") is None


@pytest.mark.skipif(
    not _HAS_MODELS,
    reason="TireAgent() loads the compound bundles from data/models/tire_degradation/ (HF, not git)",
)
def test_the_gate_also_works_on_the_raw_fastf1_laptime_column():
    """Reject a neutralised candidate on the raw FastF1 Timedelta path."""
    from src.agents.tire_agent import TireAgent

    agent = TireAgent()
    agent.laps_df = pd.DataFrame(
        {
            "Driver": ["NOR"],
            "Compound": ["MEDIUM"],
            "TyreLife": [2.0],
            "LapNumber": [36.0],
            "LapTime": [pd.Timedelta(seconds=137.757)],
        }
    )
    agent.session_meta = {"fastest_lap_s": 81.372}

    assert agent._fresh_reference("NOR", "C3") is None
