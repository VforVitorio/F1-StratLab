"""Exercise checkpoint-specific decoding through the lazy radio pipeline."""

import hashlib
import sys
from types import SimpleNamespace

import torch

from src.agents import radio_agent


class _SentimentModel(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer("logits", torch.empty(3, 3))

    def forward(self, index):
        return SimpleNamespace(logits=self.logits[index])


def test_sentiment_decoding_follows_loaded_weights(monkeypatch, tmp_path):
    legacy_order = ("negative", "neutral", "positive")
    verified_order = ("positive", "neutral", "negative")
    nlp_dir = tmp_path / "models" / "nlp"
    checkpoint = nlp_dir / "bert_sentiment_v1" / "best_roberta_sentiment_model.pt"
    checkpoint.parent.mkdir(parents=True)
    logits = 2 * torch.eye(3)
    torch.save({"logits": logits}, checkpoint)
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    monkeypatch.setattr(radio_agent, "_VERIFIED_SENTIMENT_SHA256", digest, raising=False)

    def tokenize(text, **_):
        return {"index": torch.tensor([int(text)])}

    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoTokenizer=SimpleNamespace(from_pretrained=lambda *_: tokenize),
            AutoModelForSequenceClassification=SimpleNamespace(
                from_pretrained=lambda *_, **__: _SentimentModel(),
            ),
        ),
    )
    cfg = radio_agent.RadioAgentCFG(device="cpu")
    monkeypatch.setattr(radio_agent, "CFG", cfg)
    monkeypatch.setattr(radio_agent, "_DATA_ROOT", tmp_path)
    monkeypatch.setattr(cfg, "_load_intent_model", lambda *_: (None, ()))
    monkeypatch.setattr(cfg, "_load_ner_model", lambda *_: (None, None, {}, {}))

    hashed_streams = []
    loaded_streams = []
    file_digest = hashlib.file_digest
    torch_load = torch.load

    def track_digest(stream, algorithm):
        hashed_streams.append(stream)
        return file_digest(stream, algorithm)

    def track_load(stream, **kwargs):
        loaded_streams.append(stream)
        return torch_load(stream, **kwargs)

    monkeypatch.setattr(hashlib, "file_digest", track_digest)
    monkeypatch.setattr(torch, "load", track_load)

    def check_predictions(order, scores):
        for index, label in enumerate(order):
            confidence = float(scores[index].softmax(dim=-1).max())
            assert radio_agent.predict_sentiment(str(index)) == (label, confidence)

    check_predictions(verified_order, logits)

    cfg.sentiment_labels = legacy_order
    check_predictions(legacy_order, logits)
    cfg.sentiment_labels = None
    check_predictions(verified_order, logits)
    assert len(hashed_streams) == len(loaded_streams) == 1
    assert hashed_streams[0] is loaded_streams[0]

    replacement_logits = 3 * torch.eye(3)
    torch.save({"logits": replacement_logits}, checkpoint)
    cfg._pipeline = None
    check_predictions(legacy_order, replacement_logits)
    cfg.sentiment_labels = ("a", "b", "c")
    check_predictions(cfg.sentiment_labels, replacement_logits)
    assert len(hashed_streams) == len(loaded_streams) == 2
    assert hashed_streams[1] is loaded_streams[1]
    assert hashed_streams[0] is not hashed_streams[1]
