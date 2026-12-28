"""Resolve per-race radio identities and read private transcript caches."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from src.f1_strat_manager.gp_slugs import resolve_gp_slug

logger = logging.getLogger(__name__)

UNUSABLE_STATUSES = ("silence", "unintelligible")
RETRYABLE_STATUSES = ("missing_audio", "transcription_failed")


def transcript_is_final(entry: dict) -> bool:
    """Whether an entry can be reused without accessing Whisper or audio."""
    status = entry.get("status")
    if status in RETRYABLE_STATUSES:
        return False
    return (
        bool(transcript_text(entry))
        or status in UNUSABLE_STATUSES
        or entry.get("quality") == "unintelligible"
    )


def transcript_text(entry: dict) -> str:
    """Return only text eligible for delivery to consumers."""
    text = entry.get("text")
    if (
        not isinstance(text, str)
        or entry.get("status") in UNUSABLE_STATUSES + RETRYABLE_STATUSES
        or entry.get("quality") == "unintelligible"
    ):
        return ""
    return text if text.strip() else ""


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


def _read_cache_file(path: Path) -> dict:
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(entries, dict):
        raise ValueError("Transcript cache must contain an object")
    return entries


def read_local_transcripts(path: Path, *, model: str | None = None) -> dict:
    """Read private entries, suppressing text explicitly marked unusable."""
    try:
        entries = _read_cache_file(path)
    except (OSError, ValueError) as exc:
        logger.warning("Transcript cache unreadable (%s)", type(exc).__name__)
        return {}
    results = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        if model is not None and entry.get("model") != model:
            alternates = entry.get("alternates")
            alternate = alternates.get(model) if isinstance(alternates, dict) else None
            if isinstance(alternate, dict) and alternate.get("model") == model:
                entry = alternate
            elif entry.get("model") is not None:
                continue
        results[key.replace("\\", "/")] = {**entry, "text": transcript_text(entry)}
    return results


def read_transcripts(path: Path, year: int, slug: str, *, model: str | None = None) -> dict:
    """Load both sources, preferring final results and usable text for the same model."""
    private = os.getenv("F1_STRAT_TRANSCRIPTS_ROOT")
    paths = [path]
    if private:
        root = Path(private).expanduser().resolve()
        source = (root / str(year) / resolve_gp_slug(slug) / "transcripts.json").resolve()
        if source.is_relative_to(root) and source != path.resolve():
            paths.append(source)
    entries: dict[str, dict] = {}
    for source in paths:
        for key, entry in read_local_transcripts(source, model=model).items():
            current = entries.get(key)
            if current is None:
                entries[key] = entry
                continue
            same_model = entry.get("model") is not None and entry["model"] == current.get("model")
            improves_text = same_model and transcript_text(entry) and not transcript_text(current)
            if improves_text or (transcript_is_final(entry) and not transcript_is_final(current)):
                entries[key] = entry
    return entries


def save_transcripts(path: Path, updates: dict[str, dict]) -> None:
    """Merge new entries atomically and back up malformed local caches before replacement."""
    from filelock import FileLock

    private = os.getenv("F1_STRAT_TRANSCRIPTS_ROOT")
    if not updates or (
        private and path.resolve().is_relative_to(Path(private).expanduser().resolve())
    ):
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=5, preserve_lock_file=True):
        corrupt = False
        try:
            entries = _read_cache_file(path)
        except ValueError:
            entries = {}
            corrupt = True
        keys = {key.replace("\\", "/"): key for key in entries}
        changed = False
        for key, entry in updates.items():
            stored_key = keys.get(key, key)
            current = entries.get(stored_key)
            slot = entries
            if isinstance(current, dict):
                if current.get("model") != entry.get("model"):
                    slot = current.setdefault("alternates", {})
                    if not isinstance(slot, dict):
                        raise ValueError("Transcript alternates must contain an object")
                    stored_key = entry["model"]
                    current = slot.get(stored_key)
                elif "alternates" in current:
                    entry = {**entry, "alternates": current["alternates"]}
            if (
                isinstance(current, dict)
                and current.get("model") == entry.get("model")
                and transcript_is_final(current)
            ):
                continue
            if current != entry:
                slot[stored_key] = entry
                changed = True
        if changed:
            tmp = None
            try:
                with NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=path.parent, delete=False
                ) as stream:
                    tmp = Path(stream.name)
                    json.dump(entries, stream, ensure_ascii=False, indent=2)
                if corrupt:
                    backup = path.with_name(f"{path.name}.corrupt-{uuid4().hex}.bak")
                    # Preserve the original bytes and permissions before swapping the live name.
                    os.link(path, backup)
                os.replace(tmp, path)
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)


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
        if (
            key
            and not transcript_is_final(entries.get(key, {}))
            and not (root / "raw" / "radio_audio" / key).is_file()
        ):
            missing.add(key)
    return missing
