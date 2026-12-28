"""Detect local loss of tracked evaluation data during cache operations."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git checkout")
def test_every_tracked_data_file_is_still_on_disk():
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", "data/"],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout.split("\0")
    missing = [path for path in tracked if path and not (ROOT / path).exists()]

    assert not missing, f"Tracked data files missing from the working tree: {missing[:8]}"
