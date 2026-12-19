"""Rebuild the N14 safety-car model and labeled data in a staging directory."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.base import clone
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    roc_auc_score,
)

TARGET = "sc_within_3_laps"
MODEL_DIR = Path("models/safety_car_probability")
PARQUET = Path("processed/sc_labeled/sc_labeled_2023_2025.parquet")
MODEL_FILE = "lgbm_sc_v1.pkl"
CALIBRATOR_FILE = "calibrator_sc_v1.pkl"
MANIFEST_FILE = "feature_list_v1.json"
LAP_TIMES = ("lap_time_mean", "lap_time_std", "lap_time_min")


def preprocess(frame: pd.DataFrame, fit_years: tuple[int, ...]) -> pd.DataFrame:
    """Apply N14's race-local transforms with training-only fallback medians."""
    frame = frame.copy()
    race_key = ["year", "race_id"]
    fit_rows = frame["year"].isin(fit_years)
    for column in (*LAP_TIMES, "lap_time_cv", "lap_time_trend_5"):
        race_median = frame.groupby(race_key)[column].transform("median")
        fallback = frame.loc[fit_rows, column].median()
        frame[column] = frame[column].fillna(race_median).fillna(fallback)
    for column in LAP_TIMES:
        by_race = frame.groupby(race_key)[column]
        mean = by_race.transform("mean")
        std = by_race.transform("std").clip(lower=0.01)
        frame[f"{column}_z"] = (frame[column] - mean) / std
    for column in ("track_temp", "air_temp", "humidity", "track_temp_delta"):
        filled = frame.groupby(race_key)[column].transform(lambda race: race.ffill().bfill())
        frame[column] = filled.fillna(filled.loc[fit_rows].median())
    frame["anomaly_and_yellow"] = (
        (frame["driver_anomaly_hard_count"] > 0) & (frame["yellow_escalation_count"] > 0)
    ).astype(int)
    frame["lap1_chaos"] = (frame["is_lap1"] * frame["n_drivers_delta"].abs()).astype(int)
    return frame


def fit_model(original: LGBMClassifier, frame: pd.DataFrame, features: list[str]) -> LGBMClassifier:
    """Refit the published estimator with the fixed N14 three-lap weights."""
    y = frame[TARGET].astype(int)
    model = clone(original).set_params(n_jobs=2)
    return model.fit(frame[features], y, sample_weight=1 + y)


def scores(y: pd.Series, probabilities: np.ndarray) -> dict[str, float]:
    """Score the same holdout labels on either probability scale."""
    return {
        "average_precision": float(average_precision_score(y, probabilities)),
        "roc_auc": float(roc_auc_score(y, probabilities)),
        "brier": float(brier_score_loss(y, probabilities)),
    }


def rebuild(data_root: Path, output: Path) -> None:
    """Check baseline parity and export the corrected artifacts together."""
    from src.strategy.eval.sc_prior import SC_PRIOR_DEFINITION, add_sc_prior

    source = data_root / MODEL_DIR
    published = json.loads((source / MANIFEST_FILE).read_text(encoding="utf-8"))
    original = joblib.load(source / MODEL_FILE)
    original_calibrator = joblib.load(source / CALIBRATOR_FILE)
    features = published["features"]
    if published["target"] != TARGET or features != original.feature_name_:
        raise ValueError("The published model does not match the N14 feature and target contract")

    raw = pd.read_parquet(data_root / PARQUET)
    train_years = (2023, 2024)
    train_rows = raw["year"].isin(train_years)
    test_rows = raw["year"].eq(2025)
    y_test = raw.loc[test_rows, TARGET].astype(int)

    # Replay with the old prior before changing the labeled data.
    baseline = preprocess(raw, train_years)
    baseline_test = baseline.loc[test_rows, features]
    original_raw = original.predict_proba(baseline_test, num_threads=2)[:, 1]
    replay = fit_model(original, baseline.loc[train_rows], features)
    replay_raw = replay.predict_proba(baseline_test)[:, 1]
    np.testing.assert_allclose(replay_raw, original_raw, rtol=0, atol=1e-12)
    replay_error = float(np.max(np.abs(replay_raw - original_raw)))

    corrected = add_sc_prior(raw)
    validation = preprocess(corrected.loc[train_rows], (2023,))
    fit_2023 = validation.loc[validation["year"].eq(2023)]
    val_2024 = validation.loc[validation["year"].eq(2024)]
    validation_model = fit_model(original, fit_2023, features)
    validation_raw = validation_model.predict_proba(val_2024[features])[:, 1]
    y_validation = val_2024[TARGET].astype(int)
    calibrator = LogisticRegression(C=1.0, solver="lbfgs", max_iter=1000)
    calibrator.fit(validation_raw.reshape(-1, 1), y_validation)

    precision, recall, thresholds = precision_recall_curve(y_validation, validation_raw)
    f2 = 5 * precision * recall / (4 * precision + recall + 1e-10)
    best_idx = int(np.argmax(f2[:-1]))

    final = preprocess(corrected, train_years)
    model = fit_model(original, final.loc[train_rows], features)
    candidate_raw = model.predict_proba(final.loc[test_rows, features])[:, 1]
    original_calibrated = original_calibrator.predict_proba(original_raw.reshape(-1, 1))[:, 1]
    candidate_calibrated = calibrator.predict_proba(candidate_raw.reshape(-1, 1))[:, 1]
    comparison = {
        "original": {
            "raw": scores(y_test, original_raw),
            "calibrated": scores(y_test, original_calibrated),
        },
        "candidate": {
            "raw": scores(y_test, candidate_raw),
            "calibrated": scores(y_test, candidate_calibrated),
        },
    }
    candidate_scores = comparison["candidate"]["raw"]
    prevalence = float(y_test.mean())
    manifest = {
        "model_version": "lgbm_sc_v1_race_prior",
        "inference_note": "Apply the bundled Platt calibrator once to the raw three-lap probability.",
        "features": features,
        "feature_definitions": {"circuit_sc_rate": SC_PRIOR_DEFINITION},
        "target": TARGET,
        "train_years": train_years,
        "test_year": 2025,
        "preprocessing": "N14 v3 with stage-specific training-only fallback medians",
        "model_parameters": model.get_params(),
        "sample_weight": f"1 + {TARGET}",
        "best_threshold": float(thresholds[best_idx]),
        "threshold_source": {
            "year": 2024,
            "predictor_train_years": [2023],
            "scale": "raw",
            "selection_metric": "F2",
            "f2": float(f2[best_idx]),
        },
        "calibration": {
            "method": "platt",
            "fitted_on": "2024 raw probabilities from the 2023-only model",
            "coef": float(calibrator.coef_[0, 0]),
            "intercept": float(calibrator.intercept_[0]),
        },
        "metrics": {
            "test_auc_pr": candidate_scores["average_precision"],
            "test_auc_roc": candidate_scores["roc_auc"],
            "baseline_auc_pr": prevalence,
        },
        "target_comparison": {
            "3-lap": {
                "target_col": TARGET,
                "auc_pr": candidate_scores["average_precision"],
                "auc_roc": candidate_scores["roc_auc"],
                "baseline": prevalence,
                "lift": round(candidate_scores["average_precision"] / prevalence, 3),
            },
        },
        "baseline_replay_max_abs_error": replay_error,
        "holdout_comparison": comparison,
    }

    output.mkdir(parents=True, exist_ok=False)
    model_dir = output / "data" / MODEL_DIR
    parquet_path = output / "data" / PARQUET
    model_dir.mkdir(parents=True)
    parquet_path.parent.mkdir(parents=True)
    corrected.to_parquet(parquet_path, index=False)
    joblib.dump(model, model_dir / MODEL_FILE)
    joblib.dump(calibrator, model_dir / CALIBRATOR_FILE)
    (model_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Baseline replay max absolute error: {replay_error:.3g}")
    print(json.dumps(comparison, indent=2))
    print(f"Exported to {output}")


def main() -> None:
    """Run the rebuild against a read-only input root and a fresh output root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data_root = args.data_root.resolve()
    output = args.output.resolve()
    if output.is_relative_to(Path("data").resolve()) or output.is_relative_to(data_root):
        parser.error("--output must be outside the live and input data roots")
    if output.exists():
        parser.error("--output must be a fresh directory")
    rebuild(data_root, output)


if __name__ == "__main__":
    main()
