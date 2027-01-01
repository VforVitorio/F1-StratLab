"""Shared skip-guards for tests that need Hugging-Face-hosted model weights or data.

``tests/README``-equivalent for this file: most of the suite runs against
``data/`` (models + processed parquet), which is fetched from Hugging Face on
first use and absent on CI runners by design (see CLAUDE.md section 9 /
"Data / models are NOT in git"). Individual test files used to each hand-roll
their own ``_HAS_MODELS = (path).exists()`` + ``pytest.mark.skipif(...)`` pair
-- 22 near-identical copies of the tire-degradation-routing-config check alone
(21 module-level ``skipif`` guards plus one fixture-scope ``pytest.skip``), two
of which had already drifted to ``.is_file()`` instead of ``.exists()``.
Import the constants below instead of restating the check.

Tests that gate on a DIFFERENT model artifact (overtake, pit prediction, lap
time) are intentionally NOT covered here -- collapsing those into one boolean
would hide the fact that they need a different file present, which is real
information, not duplication.
"""

from __future__ import annotations

import json
import sys
from importlib import import_module
from pathlib import Path

import pytest

if sys.platform == "win32":
    # The arcade tests do not exercise gamepad input. Disabling pyglet's
    # process-wide XInput polling thread keeps it out of later test teardown.
    try:
        import pyglet
    except ImportError:
        pass
    else:
        pyglet.options["win32_disable_xinput"] = True
        pyglet.options["audio"] = ("silent",)

ROOT = Path(__file__).parent.parent

HAS_TIRE_MODELS = (ROOT / "data" / "models" / "tire_degradation" / "routing_config.json").exists()
skip_no_tire_models = pytest.mark.skipif(
    not HAS_TIRE_MODELS,
    reason="data/models/ not present (CI runner without model weights)",
)


@pytest.fixture(scope="module")
def plan_agent_artifacts(tmp_path_factory):
    """Supply import-time artifacts for tests that pass fixed outputs to real scoring."""
    import joblib
    import pandas as pd

    from src.f1_strat_manager.data_cache import get_data_root

    configs = {
        "models/tire_degradation/routing_config.json": {},
        "models/tire_degradation/mc_dropout_calibration.json": {"C2": {"mean_sigma_s": 0.1}},
        "models/tire_degradation/encoding_maps.json": {
            "team_id": {},
            "compound_id": {},
            "absolute_compound_id": {},
            "compound_hardness": {},
        },
        "models/overtake_probability/model_config.json": {
            "features": [],
            "categorical_features": [],
            "optimal_threshold": 0.5,
        },
        "models/safety_car_probability/feature_list_v1.json": {
            "features": [],
            "best_threshold": 0.5,
        },
    }
    weights = (
        "models/overtake_probability/lgbm_overtake_v1.pkl",
        "models/overtake_probability/calibrator.pkl",
        "models/safety_car_probability/lgbm_sc_v1.pkl",
        "models/safety_car_probability/calibrator_sc_v1.pkl",
    )
    tables = {
        "processed/circuit_clustering/circuit_clusters_k4.parquet": {
            "GP_Name": ["Lusail"],
            "Cluster": [0],
        },
        "processed/sc_labeled/sc_labeled_2023_2025.parquet": {
            "year": [2025],
            "event_name": ["Lusail"],
            "circuit_sc_rate": [0.1],
        },
    }
    data_root = get_data_root()
    if all((data_root / path).is_file() for path in (*configs, *weights, *tables)):
        yield
        return

    root = tmp_path_factory.mktemp("plan_artifacts")
    for path, config in configs.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(config), encoding="utf-8")
    for path in weights:
        joblib.dump(None, root / path)
    for path, columns in tables.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns).to_parquet(target)

    imported_before = set(sys.modules)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("F1_STRAT_DATA_ROOT", str(root))
            import_module("src.agents.tire_agent")
            import_module("src.agents.race_situation_agent")
        yield
    finally:
        # Drop project imports that may retain references to the synthetic model configs.
        for name in sorted(sys.modules.keys() - imported_before, reverse=True):
            if name.startswith("src."):
                module = sys.modules.pop(name)
                parent_name, _, attr = name.rpartition(".")
                parent = sys.modules.get(parent_name)
                if parent is not None and vars(parent).get(attr) is module:
                    delattr(parent, attr)
