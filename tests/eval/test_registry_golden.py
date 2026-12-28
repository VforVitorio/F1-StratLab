"""Golden acceptance tests for the eval harness (#206).

Data-tier: these need ``data/models/`` + the labeled holdouts, so they are
skipped on CI runners (marked ``data`` and guarded like the other model-backed
tests) and run locally where the weights are present. They lock the harness's
retro-validation contract - the three claims #206 must keep true:

- the registry reconciles the pace 0.392 -> 0.4104 divergence to the canonical;
- calibration "finds" the known-broken pit P05-P95 coverage (176/252) as drift;
- reproduction re-derives overtake AUC-PR back to its published 0.5491.

They call the ``collect_*`` functions (pure, no report I/O) so the assertions
test the harness logic, not the markdown writer.

WARNING, and it has already cost this repo once. Because CI cannot run these, a
red test here is INVISIBLE to every pull request. The pit-coverage golden was
written against 0.7047, the holdout was regenerated to 0.7024 in the same week,
and the assertion sat failing for months with every PR going green over it
(#634). **Run this directory locally before promoting to main.** A green CI is
not evidence that these passed; it is evidence that they did not run.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent.parent
_HAS_MODELS = (ROOT / "data" / "models" / "overtake_probability" / "model_config.json").exists()

requires_models = pytest.mark.skipif(not _HAS_MODELS, reason="model config absent")


@pytest.mark.data
@requires_models
def test_registry_reconciles_pace_divergence():
    """The registry pins pace canonical = 0.4104 and keeps 0.392 as superseded."""
    from src.strategy.eval.registry import collect_entries

    pace = [e for e in collect_entries() if e.model == "pace" and e.metric == "mae_test_s"]
    canonical = [e for e in pace if e.canonical]
    superseded = [e for e in pace if not e.canonical]

    assert len(canonical) == 1, "exactly one canonical pace entry"
    assert canonical[0].value == pytest.approx(0.4104)
    assert any(e.value == pytest.approx(0.392) for e in superseded), "0.392 kept for provenance"


@pytest.mark.slow
@pytest.mark.data
@requires_models
def test_calibration_flags_pit_coverage_drift():
    """The pit P05-P95 coverage surfaces and is flagged as drift.

    The drift assertion is what this test is FOR. The exact value is provenance,
    and it moved once: this test was written against 0.7047, then `ccc213d`
    regenerated the N15 holdout from raw laps, computed 0.7024, wrote that into
    the report, and left the assertion on the old number. So the golden was born
    red and stayed red, because `tests/eval/` is data-gated and CI runners have
    no dataset to run it with. Nobody was ever told (#634).

    176/252 is the current value, and it moved once more for a reason worth writing
    down: removing the duplicated 2023 Spanish GP took its stops out of the pool the
    holdout builds its per-circuit and per-team aggregates from (`_collect_pit_stops`
    globs the raw tree; Spain now contributes 0 stops against Barcelona's 136). The
    denominator is unchanged at 252 because the coverage is scored on 2025, so what
    moved is one 2025 stop's interval, through an aggregate that had been counting one
    weekend twice. 177 -> 176.

    Before that, 177/252: the alias fix in #629 was checked against it and moved it by
    exactly nothing (it moved P50 MAE by -0.0045 s instead).
    """
    from src.strategy.eval.calibration import _pit_quantile_coverage

    pit = [r for r in _pit_quantile_coverage() if r.model == "pit_duration"]
    assert len(pit) == 1
    assert pit[0].value == pytest.approx(176 / 252, abs=1e-6)
    assert pit[0].status == "drift", "coverage below 0.90 nominal must flag drift"


@pytest.mark.slow
@pytest.mark.data
@requires_models
def test_reproduction_matches_overtake_auc_pr():
    """Overtake AUC-PR re-derives to the published 0.5491 within tolerance."""
    from src.strategy.eval.reproduce import _overtake_auc_pr

    result = _overtake_auc_pr()
    assert result.status == "reproduced"
    assert result.reproduced == pytest.approx(0.5491, abs=0.01)


def test_calibration_collection_reports_scores_under_the_correct_model(monkeypatch):
    from src.strategy.eval import calibration

    monkeypatch.setattr(
        calibration, "load_sc_predictions", lambda: (np.array([1]), None, np.array([0.75]))
    )
    monkeypatch.setattr(
        calibration, "load_undercut_predictions", lambda: (np.array([1]), None, np.array([0.5]))
    )
    for stage, model, metric in [
        ("_overtake_calibration", "overtake", "ece"),
        ("_pit_quantile_coverage", "pit_duration", "coverage"),
        ("_tcn_mc_sigma", "tire_degradation", "sigma"),
    ]:
        row = calibration.CalibrationResult(model, metric, None, None, "pending", "no data")
        monkeypatch.setattr(calibration, stage, lambda row=row: [row])

    results = calibration.collect_results()

    assert [row.model for row in results] == [
        "overtake",
        "safety_car",
        "safety_car",
        "undercut",
        "undercut",
        "pit_duration",
        "tire_degradation",
    ]
    assert {row.model: row.value for row in results if row.metric == "brier_calibrated"} == {
        "safety_car": pytest.approx(0.0625),
        "undercut": pytest.approx(0.25),
    }
