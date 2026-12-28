"""Golden tests for the #303/#304 NLP eval harness.

The gated-stage contract is hermetic (authored data). The intent reproduction +
NR-08 column-order verdict are data-tier: they load pickled weights, so they run
locally and skip on CI without ``data/models/``.

Three of them need a LABEL SET as well as the weights, and the skips have to say
so separately. Scoring intent or NER against nothing returns a ``pending`` row,
which these tests read as a failure; gating them on the weights alone made them
fail on any machine that had the weights and not the labels.

Both label files are on the Hub since #1130 and both are covered by
``_DEFAULT_MODEL_PATTERNS``, so a skip here now means the download did not run
rather than that the file does not exist.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def _models_file(*parts: str) -> Path:
    """A model artefact at the path the stage reads.

    Every probe in this module goes through `get_data_root()` / `get_models_root()`
    rather than `ROOT / "data"`, because `F1_STRAT_DATA_ROOT` moves what the code
    reads and a probe anchored on the repo does not follow it. A probe that MISSES
    while the code hits degrades to a skip, which is harmless; a probe that HITS
    while the code misses turns a skip into a hard failure, and that is what a
    repo-anchored probe produced under the override (three failures, none of them a
    real defect).
    """
    from src.f1_strat_manager.data_cache import get_models_root

    return get_models_root().joinpath(*parts)


def _processed_dir() -> Path:
    """``<data root>/processed``, for the same reason as above."""
    from src.f1_strat_manager.data_cache import get_data_root

    return get_data_root() / "processed"


def _label_file(name: str) -> Path:
    """A label file at the path the stage reads, for the same reason as above."""
    return _processed_dir() / "radio_nlp" / name


_HAS_INTENT_HEAD = _models_file("nlp", "intent_setfit_modernbert_v1", "model_head.pkl").exists()
_HAS_NER_CFG = _models_file("nlp", "ner_v1", "model_config.json").exists()
_HAS_NER_MODEL = _models_file("nlp", "ner_v1", "bert_bio_v1", "bert_bio_state_dict.pt").exists()
_HAS_RCM_CORPUS = bool(list(_processed_dir().glob("race_radios/2025/*/rcm.parquet")))


# The label sets the intent and NER stages score against. Both are on the Hub
# under `data/processed/radio_nlp/` (#1130). The probes stay because CI runs
# without `data/` at all, and because a machine can hold the weights and not the
# labels: before they were published that combination failed three tests it had
# no way to pass, and CI never saw it because there the weights are absent too.
_HAS_INTENT_LABELS = _label_file("intent_labeled_data.csv").exists()
_HAS_NER_ANNOTATIONS = _label_file("f1_radio_entity_annotations.json").exists()


def test_rcm_classifier_maps_known_events():
    """Hermetic: the ported N23 rule-based classifier maps representative rows."""
    from src.strategy.eval.nlp import _classify_rcm_event

    assert (
        _classify_rcm_event("SafetyCar", "", None, None, "SAFETY CAR DEPLOYED")
        == "SAFETY_CAR_DEPLOYED"
    )
    assert _classify_rcm_event("Flag", "BLUE", None, None, "WAVED BLUE FLAG") == "BLUE_FLAG"
    assert _classify_rcm_event("Drs", "", None, None, "DRS ENABLED") == "DRS_ENABLED"
    yellow_sector = _classify_rcm_event(
        "Flag", "DOUBLE YELLOW", "Sector", 20, "DOUBLE YELLOW SECTOR 20"
    )
    assert yellow_sector == "YELLOW_FLAG_SECTOR"
    assert _classify_rcm_event("Other", "", None, None, "SOMETHING UNMAPPED") == "OTHER"


def test_gold_bio_tags_align_to_split_words():
    """Hermetic: char-offset gold entities become word-level BIO over text.split()."""
    from src.strategy.eval.nlp import _gold_bio_tags

    text = "Box now Hamilton"
    # "Hamilton" starts at char 8
    words, tags = _gold_bio_tags(text, [[8, 16, "ACTION"]])
    assert words == ["Box", "now", "Hamilton"]
    assert tags == ["O", "O", "B-ACTION"]


@pytest.mark.data
@pytest.mark.skipif(not _HAS_INTENT_HEAD, reason="intent head not downloaded")
def test_intent_predict_proba_order_is_aligned():
    """NR-08: the production predict_proba decode reads the correct class (no swap)."""
    from src.strategy.eval.nlp import verify_intent_column_order

    verdict = verify_intent_column_order()
    assert verdict.status == "reproduced"
    assert verdict.value == 1.0


def test_historical_alerts_keep_rejected_positives_and_freeze_selection():
    import numpy as np

    from src.strategy.eval import nlp

    names = ("INFORMATION", "PROBLEM", "ORDER", "WARNING", "QUESTION")
    labels = np.arange(529) % len(names)
    _, validation, test = nlp._n21_split(labels)
    truth = [names[label] for label in labels]
    predicted = np.zeros(529, dtype=int)
    confidence = np.full(529, 0.99)
    messages = np.full(529, "Synthetic speech", dtype=object)
    pos = validation[np.isin(labels[validation], [1, 3])]
    neg = validation[~np.isin(labels[validation], [1, 3])]
    predicted[[pos[0], neg[0], neg[1]]] = 1
    confidence[[pos[0], neg[0], neg[1]]] = [0.45, 0.31, 0.50]
    messages[pos[1]] = "[static]"

    def evaluate():
        return {
            row.metric: row
            for row in nlp._historical_alert_rows(messages, truth, predicted, confidence)
        }

    original = evaluate()
    assert {row.status for row in original.values()} == {"reconstructed"}
    assert original["exploratory_cutoff"].value == 0.35
    baseline = original["validation_baseline"].detail
    cutoff = original["validation_confidence_0.35"].detail
    assert "TP=1, FP=2" in baseline
    assert f"TP=1, FP=1, FN={len(pos) - 1}" in cutoff
    assert "coverage 0.9747 (77/79" in cutoff
    assert "FN by eligibility=1, confidence=0" in cutoff
    assert "Synthetic speech" not in cutoff and "[static]" not in cutoff

    predicted[test] = 3
    confidence[test] = 0.35
    changed = evaluate()
    assert changed["historical_test_exploratory"] != original["historical_test_exploratory"]
    assert changed["exploratory_cutoff"] == original["exploratory_cutoff"]
    assert changed["validation_confidence_0.35"] == original["validation_confidence_0.35"]

    # Even a complete reduction in false alerts cannot justify dropping a baseline TP.
    messages[pos[0]] = "[static]"
    assert evaluate()["exploratory_cutoff"].value is None


def test_historical_alerts_block_missing_or_unrecognized_corpus(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    import numpy as np

    from src.strategy.eval import nlp

    monkeypatch.setattr(nlp, "get_data_root", lambda: tmp_path)
    monkeypatch.setattr(nlp, "get_models_root", lambda: tmp_path / "models")
    predictions, _, historical = nlp._intent_run(historical=True)
    assert predictions is None
    assert historical[0].status == "pending"
    assert historical[0].detail == "intent CSV absent"

    path = tmp_path / "processed" / "radio_nlp" / "intent_labeled_data.csv"
    path.parent.mkdir(parents=True)
    path.write_text("message,intent\nSynthetic speech,PROBLEM\n", encoding="utf-8")
    cfg = tmp_path / "models" / "nlp" / nlp._INTENT_DIR / "model_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"intent_names": nlp._N21_NAMES}), encoding="utf-8")
    encoder = SimpleNamespace(encode=lambda texts, **kwargs: texts)
    head = SimpleNamespace(classes_=np.arange(5), predict=lambda texts: np.array([1]))
    mapping = dict(enumerate(nlp._N21_NAMES))
    monkeypatch.setattr(nlp, "_load_intent_setfit_free", lambda: (encoder, head, mapping))
    predictions, _, historical = nlp._intent_run(historical=True)
    assert predictions == (["PROBLEM"], ["PROBLEM"])
    assert len(historical) == 1 and historical[0].status == "pending"
    assert "SHA-256 differs" in historical[0].detail

    path.write_text("message,intent\nSynthetic speech,UNKNOWN\n", encoding="utf-8")
    predictions, _, historical = nlp._intent_run(historical=True)
    assert predictions is None
    assert historical[0].detail == "unknown intent labels"


@pytest.mark.parametrize("filename", ["model_head.pkl", "model.safetensors", "tokenizer.json"])
def test_historical_alerts_reject_compatible_model_changes(tmp_path, monkeypatch, filename):
    import hashlib
    import json
    from types import SimpleNamespace

    import numpy as np

    from src.strategy.eval import nlp

    monkeypatch.setattr(nlp, "get_data_root", lambda: tmp_path)
    monkeypatch.setattr(nlp, "get_models_root", lambda: tmp_path / "models")
    csv = tmp_path / "processed" / "radio_nlp" / "intent_labeled_data.csv"
    csv.parent.mkdir(parents=True)
    content = b"message,intent\nSynthetic speech,PROBLEM\n"
    csv.write_bytes(content)
    monkeypatch.setattr(nlp, "_N21_CSV_SHA256", hashlib.sha256(content).hexdigest())

    model_dir = tmp_path / "models" / "nlp" / nlp._INTENT_DIR
    model_dir.mkdir(parents=True)
    (model_dir / "model_config.json").write_text(
        json.dumps({"intent_names": nlp._N21_NAMES}), encoding="utf-8"
    )
    for name in nlp._N21_MODEL_SHA256:
        path = model_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(b"fixture")
    manifest = {
        name: hashlib.sha256((model_dir / name).read_bytes()).hexdigest()
        for name in nlp._N21_MODEL_SHA256
    }
    monkeypatch.setattr(nlp, "_N21_MODEL_SHA256", manifest)
    (model_dir / filename).write_bytes(b"replacement")

    encoder = SimpleNamespace(encode=lambda texts, **kwargs: texts)
    head = SimpleNamespace(
        classes_=np.arange(5),
        predict=lambda texts: np.array([1]),
        predict_proba=lambda texts: np.array([[0, 1, 0, 0, 0]]),
    )
    mapping = dict(enumerate(nlp._N21_NAMES))
    monkeypatch.setattr(nlp, "_load_intent_setfit_free", lambda: (encoder, head, mapping))
    predictions, order, historical = nlp._intent_run(historical=True)
    assert predictions == (["PROBLEM"], ["PROBLEM"])
    assert order.status == "reproduced"
    assert len(historical) == 1 and historical[0].status == "pending"
    assert historical[0].detail == f"N21 model artifact SHA-256 differs: {filename}"


@pytest.mark.data
@pytest.mark.skipif(not _HAS_INTENT_HEAD, reason="intent model not downloaded")
@pytest.mark.skipif(not _HAS_INTENT_LABELS, reason="intent_labeled_data.csv not downloaded")
def test_intent_and_alert_reproduction_on_the_labeled_sample():
    """Setfit-free reproduction runs and beats chance on the labeled set."""
    from src.strategy.eval.nlp import (
        _intent_run,
        reproduce_alert_precision,
        reproduce_intent,
    )

    predictions, order, historical = _intent_run(historical=True)
    assert predictions is not None
    rows = {r.metric: r for r in reproduce_intent(predictions)}
    assert rows["accuracy"].status != "pending"
    assert rows["accuracy"].value is not None and rows["accuracy"].value > 0.5
    assert "weighted_f1" in rows
    alert_rows = {r.metric: r for r in reproduce_alert_precision(predictions)}
    assert alert_rows["precision"].status == "reproduced"
    assert alert_rows["precision"].value is not None and alert_rows["precision"].value > 0.8
    assert order.status == "reproduced"
    historical_rows = {row.metric: row for row in historical}
    assert {row.status for row in historical} == {"reconstructed"}
    assert "Training lineage is unknown" in historical_rows["provenance"].detail
    assert historical_rows["validation_baseline"].value == 0.6154
    assert historical_rows["historical_test_baseline"].value == 0.5405


@pytest.mark.data
@pytest.mark.skipif(not _HAS_NER_CFG, reason="ner model_config not downloaded")
def test_dead_ner_classes_flags_zero_f1_types():
    """NR-07: entity types with ~0 frozen-eval B-F1 are flagged untrustworthy."""
    from src.strategy.eval.nlp import dead_ner_classes

    dead, row = dead_ner_classes()
    assert row.status == "flagged"
    assert row.value == float(len(dead))
    assert len(dead) >= 1


@pytest.mark.data
@pytest.mark.skipif(not _HAS_NER_MODEL, reason="ner weights not downloaded")
@pytest.mark.skipif(
    not _HAS_NER_ANNOTATIONS, reason="f1_radio_entity_annotations.json not downloaded"
)
def test_ner_entity_f1_reproduces_headline():
    """Entity micro-F1 reproduces the frozen 0.4151 headline within tolerance (full-set optimistic)."""
    from src.strategy.eval.nlp import reproduce_ner

    rows = {r.metric: r for r in reproduce_ner()}
    assert rows["entity_f1"].status == "reproduced"
    assert rows["entity_f1"].value is not None and 0.3 < rows["entity_f1"].value < 0.6


@pytest.mark.data
@pytest.mark.skipif(not _HAS_RCM_CORPUS, reason="2025 rcm corpus not downloaded")
def test_rcm_coverage_is_high():
    """The ported parser leaves few OTHER events; overall coverage clears 0.9."""
    from src.strategy.eval.nlp import reproduce_rcm

    rows = {r.metric: r for r in reproduce_rcm()}
    assert rows["coverage"].status == "reproduced"
    assert rows["coverage"].value is not None and rows["coverage"].value > 0.9
