"""Compare the release publisher and the two public Hub cards."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent.parent

# Kept in step with `scripts/upload_hf_cards.py::_CARDS` by the first test below,
# which fails if the two lists ever diverge - a duplicated mapping that drifts is
# how the card ended up unpublished in the first place.
_CARDS = (
    ("docs/huggingface/DATASET_CARD.md", "VforVitorio/f1-strategy-dataset", "dataset"),
    ("docs/huggingface/MODEL_CARD.md", "VforVitorio/f1-strategy-models", "model"),
)


def test_the_test_and_the_publisher_agree_on_which_cards_exist():
    source = (ROOT / "scripts" / "upload_hf_cards.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    assignments = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "_CARDS"
    ]
    assert len(assignments) == 1, "upload_hf_cards._CARDS is no longer a single literal"

    published = tuple(
        tuple(ast.literal_eval(arg) for arg in call.args)
        for call in assignments[0].value.elts
        if isinstance(call, ast.Call)
    )
    assert published == _CARDS, (
        f"scripts/upload_hf_cards.py publishes {published}, this guard checks {_CARDS}"
    )


@pytest.mark.network
@pytest.mark.parametrize(("local", "repo_id", "repo_type"), _CARDS)
def test_the_published_card_matches_the_repo_copy(local, repo_id, repo_type):
    from huggingface_hub import hf_hub_download

    repo_copy = (ROOT / local).read_text(encoding="utf-8")
    downloaded = hf_hub_download(repo_id, "README.md", repo_type=repo_type)
    published = Path(downloaded).read_text(encoding="utf-8")

    assert published.strip() == repo_copy.strip(), (
        f"{repo_id} serves a card that differs from {local}. "
        f"Publish with: python scripts/upload_hf_cards.py"
    )
