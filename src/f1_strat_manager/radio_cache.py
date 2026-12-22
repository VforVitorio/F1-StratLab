"""Resolve per-race radio identities and read private transcript caches."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

from src.f1_strat_manager.gp_slugs import resolve_gp_slug

logger = logging.getLogger(__name__)


def radio_key(row: Any, year: int, slug: str) -> str:
    """Return a portable audio key. Some historical rows only carry the recording URL."""
    path = row.get("audio_path")
    if isinstance(path, str) and path:
        relative = PureWindowsPath(path)
        if relative.anchor or ".." in relative.parts or ":" in path:
            return ""
        return relative.as_posix()

    url = row.get("recording_url")
    if not isinstance(url, str) or not url.startswith(
        f"https://livetiming.formula1.com/static/{year}/"
    ):
        return ""
    filename = urlsplit(url).path.rsplit("/", 1)[-1]
    match = re.fullmatch(r"[A-Za-z0-9]+_(\d+)_\d{8}_\d{6}\.mp3", filename)
    if not match or str(row.get("driver_number")) != match[1]:
        return ""
    return f"{year}/{slug}/driver_{match[1]}/{filename}"


def read_local_transcripts(path: Path) -> dict:
    """Read one cache without importing entries from another directory."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        logger.warning("Transcript cache unreadable (%s)", type(exc).__name__)
        return {}
    if not isinstance(entries, dict):
        return {}
    return {
        key.replace("\\", "/"): entry
        for key, entry in entries.items()
        if isinstance(entry, dict)
        and isinstance(entry.get("text"), str)
        and (entry["text"].strip() or entry.get("quality") == "unintelligible")
    }


def read_transcripts(path: Path, year: int, slug: str, *, model: str | None = None) -> dict:
    """Prefer usable local entries and optionally fill gaps from a read-only cache."""
    private = os.getenv("F1_STRAT_TRANSCRIPTS_ROOT")
    paths = [path]
    if private:
        root = Path(private).expanduser().resolve()
        source = (root / str(year) / resolve_gp_slug(slug) / "transcripts.json").resolve()
        if source.is_relative_to(root) and source != path.resolve():
            paths.append(source)
    entries: dict[str, dict] = {}
    for source in paths:
        for key, entry in read_local_transcripts(source).items():
            if model is None or entry.get("model") == model:
                entries.setdefault(key, entry)
    return entries


def missing_audio(root: Path, year: int, slug: str, model: str) -> set[str]:
    """Check recording identities rather than treating a nonempty directory as complete."""
    import pyarrow.parquet as pq

    folder = root / "processed" / "race_radios" / str(year) / slug
    table = folder / "radios.parquet"
    if not table.is_file():
        return set()
    cache = root / "processed" / "radio_nlp" / str(year) / slug / "transcripts.json"
    entries = read_transcripts(cache, year, slug, model=model)
    missing = set()
    for row in pq.read_table(table).to_pylist():
        key = radio_key(row, year, slug)
        if key and key not in entries and not (root / "raw" / "radio_audio" / key).is_file():
            missing.add(key)
    return missing
