"""Verify transcript cache recovery with isolated files and synthetic entries."""

import json
from pathlib import Path

import pytest

from src.f1_strat_manager import radio_cache

CLIP = "recording.mp3"
GOOD = {"model": "tiny", "status": "ok", "text": "synthetic"}
CORRUPT = b'{"incomplete":\r\n'


@pytest.fixture
def cache_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    private_root = tmp_path / "private"
    monkeypatch.setenv("F1_STRAT_TRANSCRIPTS_ROOT", str(private_root))
    local = tmp_path / "local" / "transcripts.json"
    private = private_root / "2025" / "monaco" / "transcripts.json"
    for path in (local, private):
        path.parent.mkdir(parents=True)
    return local, private


@pytest.mark.parametrize("corrupt", [CORRUPT, b"\xff", b"[]"])
def test_corrupt_cache_is_preserved_and_rebuilt(cache_paths, corrupt):
    local, private = cache_paths
    local.write_bytes(corrupt)
    private.write_bytes(json.dumps({"private.mp3": GOOD}).encode())
    private_before = private.read_bytes()

    radio_cache.save_transcripts(local, {CLIP: GOOD})

    (backup,) = local.parent.glob("transcripts.json.corrupt-*.bak")
    assert backup.read_bytes() == corrupt
    assert radio_cache.read_local_transcripts(local) == {CLIP: GOOD}
    assert private.read_bytes() == private_before


@pytest.mark.parametrize("operation", ["link", "replace"])
def test_recovery_failure_preserves_original_and_allows_retry(cache_paths, monkeypatch, operation):
    local, _ = cache_paths
    local.write_bytes(CORRUPT)

    def fail(_source, _destination):
        raise PermissionError("synthetic filesystem failure")

    with monkeypatch.context() as patch:
        patch.setattr(radio_cache.os, operation, fail)
        with pytest.raises(PermissionError):
            radio_cache.save_transcripts(local, {CLIP: GOOD})

    assert local.read_bytes() == CORRUPT
    backups = set(local.parent.glob("transcripts.json.corrupt-*.bak"))
    assert len(backups) == (1 if operation == "replace" else 0)
    lock = local.with_suffix(".lock")
    assert set(local.parent.iterdir()) == {local, lock, *backups}

    radio_cache.save_transcripts(local, {CLIP: GOOD})

    assert radio_cache.read_local_transcripts(local) == {CLIP: GOOD}
    assert all(backup.read_bytes() == CORRUPT for backup in backups)


def test_good_local_and_corrupt_private_bytes_are_preserved(cache_paths):
    local, private = cache_paths
    original = json.dumps({CLIP: GOOD}, indent=4).encode()
    local.write_bytes(original)
    private.write_bytes(CORRUPT)
    update = {CLIP: {**GOOD, "status": "silence"}}

    radio_cache.save_transcripts(local, update)
    radio_cache.save_transcripts(private, update)

    assert local.read_bytes() == original
    assert private.read_bytes() == CORRUPT
    assert list(private.parent.iterdir()) == [private]
    assert not list(local.parent.glob("*.bak"))


@pytest.mark.parametrize(
    ("local_flags", "private_flags", "use_private"),
    [
        ({"status": "silence"}, {}, True),
        ({"status": "unintelligible"}, {}, True),
        ({"quality": "unintelligible"}, {}, True),
        ({"status": "silence"}, {"quality": "unintelligible"}, False),
        ({"status": "unintelligible"}, {"status": "silence"}, False),
        ({"status": "silence"}, {"model": "base"}, False),
        ({}, {}, False),
    ],
)
def test_private_text_precedence(cache_paths, local_flags, private_flags, use_private):
    local, private = cache_paths
    local_entry = {**GOOD, **local_flags}
    private_entry = {**GOOD, "text": "different synthetic value", **private_flags}
    local.write_bytes(json.dumps({CLIP: local_entry}).encode())
    private_before = json.dumps({CLIP: private_entry}).encode()
    private.write_bytes(private_before)

    expected = private_entry if use_private else local_entry
    expected_text = expected["text"] if use_private or not local_flags else ""
    for model in ("tiny", None):
        result = radio_cache.read_transcripts(local, 2025, "monaco", model=model)
        assert result == {CLIP: {**expected, "text": expected_text}}
    assert private.read_bytes() == private_before
