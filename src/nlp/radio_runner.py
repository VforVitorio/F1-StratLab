"""Replay-time bridge from the static OpenF1 radio corpus to the N29 Radio Agent.

Historical messages are released by lap. A private transcript cache can supply
text even when a parquet row only identifies its recording by URL. With
F1_STRAT_RADIO_MODE=on-arrival, missing clips are transcribed on the strategy
worker at the requested lap. The backend can disable transcription entirely.
"""

from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

from src.f1_strat_manager.radio_cache import (
    radio_key,
    read_transcripts,
    save_transcripts,
    transcript_is_final,
    transcript_text,
)

# Re-export the slug helpers from the lightweight standalone module so
# downstream code can keep importing them from radio_runner without
# touching ``src.f1_strat_manager`` directly. The actual table lives in
# ``f1_strat_manager.gp_slugs`` so the lazy first-run downloader in
# ``data_cache`` can resolve slugs without dragging in the full
# ``src.agents`` package init (which loads RoBERTa / BERT / Whisper).
from src.f1_strat_manager.gp_slugs import (
    COUNTRY_SLUG_BY_GP,
    resolve_gp_key,
    resolve_gp_slug,
)
from src.nlp.rcm_state import (
    ReplayRCMRow,
    ReplayRCMWindow,
    decision_times,
    offer_rcm_history,
    schedule_rcm,
)

__all__ = [
    "COUNTRY_SLUG_BY_GP",
    "resolve_gp_slug",
    "WhisperTranscriber",
    "RadioPipelineRunner",
]

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Whisper transcription — process-local singleton
# ---------------------------------------------------------------------------

class WhisperTranscriber:
    """Process-local Whisper holder that loads the model lazily on first use.

    The Whisper checkpoint (``turbo``, ``large``, etc.) is heavy enough that
    re-loading it on every :class:`RadioPipelineRunner` constructor would
    dominate the simulation startup cost. Wrapping the load behind
    :meth:`ensure_loaded` and stashing the result on the instance lets two
    runners in the same process (e.g. the smoke notebook constructing one
    runner per GP) share the weights once they have been paid for. The
    module-level :func:`_get_whisper` factory takes care of returning the
    same instance for callers that ask for the same model name; passing a
    different ``model_name`` rebuilds the singleton because Whisper has no
    runtime way to swap weights in place.

    The class deliberately keeps no audio cache or transcript cache of its
    own: those concerns belong to :class:`RadioPipelineRunner`, which knows
    what to key the cache by (the relative ``audio_path`` from the parquet)
    and where to persist it (``data/processed/radio_nlp/...``). Keeping the
    transcriber stateless w.r.t. content makes it trivially reusable across
    different GPs without an LRU eviction story.
    """

    def __init__(self, model_name: str = "turbo") -> None:
        """Configure the transcriber but defer the model load.

        ``model_name`` is the Whisper checkpoint identifier accepted by
        ``whisper.load_model`` (``tiny``, ``base``, ``small``, ``medium``,
        ``large``, ``turbo``). Stored on the instance so the cache layer
        can stamp every transcript entry with the model that produced it
        and invalidate stale entries when the user passes
        ``--whisper-model`` on a later run.
        """
        self.model_name = model_name
        self._model = None

    def ensure_loaded(self) -> None:
        """Load the Whisper checkpoint into memory on the first call.

        Subsequent calls are no-ops, so the runner can put this at the
        top of every transcribe loop without worrying about repeated
        loads. The import is local to avoid pulling Whisper into module
        import time: the radio_runner module is also imported by
        ``data_cache.ensure_radio_corpus`` (for ``resolve_gp_slug``) and
        we do not want bare-metal first-run downloads to cost a Whisper
        load that the user may never need.
        """
        if self._model is not None:
            return
        import whisper  # local import — see docstring
        logger.info("Loading Whisper model %r ...", self.model_name)
        self._model = whisper.load_model(self.model_name)

    def transcribe(self, audio_path: Path) -> dict:
        """Transcribe one clip and retain private per-segment quality scores.

        Decodes the audio with ``soundfile`` (libsndfile) and resamples
        to Whisper's native 16 kHz mono via ``librosa.resample``. We
        avoid ``librosa.load`` because on Windows it can fall back to
        the ``audioread`` backend which spawns ``ffmpeg`` with a piped
        stderr that emits cp1252 bytes, and Python's subprocess reader
        thread then crashes trying to decode that as UTF-8. Going
        through ``soundfile`` directly skips that codepath entirely and
        is also faster on the OpenF1 MP3 corpus. ``fp16`` is only
        enabled on CUDA because Whisper warns and falls back to fp32
        on CPU otherwise.

        Digital silence is identified from decoded samples. A non-silent clip
        that yields no text is unintelligible. Missing or unreadable audio raises.
        """
        if not audio_path.exists():
            raise FileNotFoundError(audio_path)
        import numpy as np
        import soundfile as sf
        audio, src_sr = sf.read(str(audio_path), dtype="float32", always_2d=False)
        if not audio.size or not np.isfinite(audio).all():
            raise ValueError("Invalid radio samples")
        duration = len(audio) / src_sr
        if not audio.any():
            return {
                "text": "",
                "duration_s": duration,
                "model": self.model_name,
                "status": "silence",
                "segments": [],
            }
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        if src_sr != 16000:
            import librosa

            audio = librosa.resample(audio, orig_sr=src_sr, target_sr=16000)
        import torch

        self.ensure_loaded()
        model = self._model
        assert model is not None
        audio = np.ascontiguousarray(audio, dtype=np.float32)
        result = model.transcribe(
            audio,
            task="transcribe",
            language="en",
            fp16=torch.cuda.is_available(),
        )
        if not isinstance(result.get("text"), str) or not isinstance(result.get("segments"), list):
            raise ValueError("Incomplete Whisper result")
        segments = result["segments"]
        text = " ".join(segment["text"].strip() for segment in segments).strip()
        scores = [
            {
                name: float(value)
                for name in ("avg_logprob", "no_speech_prob", "compression_ratio")
                if isinstance(value := segment.get(name), (float, int))
                and math.isfinite(value)
            }
            for segment in segments
        ]
        return {
            "text": text,
            "duration_s": duration,
            "model": self.model_name,
            "status": "ok" if text else "unintelligible",
            "segments": scores,
        }


_WHISPER_SINGLETON: Optional[WhisperTranscriber] = None


def _get_whisper(model_name: str) -> WhisperTranscriber:
    """Return the process-wide Whisper instance for ``model_name``.

    Builds a fresh :class:`WhisperTranscriber` on the first call (or
    when the requested model differs from the cached one) and returns
    the cached instance otherwise. Two runners constructed in the same
    process therefore share the loaded Whisper weights as long as they
    use the same checkpoint, which is the common case for an
    interactive CLI or backend session that simulates multiple GPs in
    a row.
    """
    global _WHISPER_SINGLETON
    if (
        _WHISPER_SINGLETON is None
        or _WHISPER_SINGLETON.model_name != model_name
    ):
        _WHISPER_SINGLETON = WhisperTranscriber(model_name)
    return _WHISPER_SINGLETON


# ---------------------------------------------------------------------------
# RadioPipelineRunner
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RadioReadiness:
    """Private replay gate for one recognition result."""

    lap: int | None
    session_ns: int | None
    has_session_gate: bool


@dataclass
class RadioPipelineRunner:
    """Replay-time facade over the static OpenF1 radio + RCM corpus for one GP.

    Constructed once per simulation run with the year, the friendly GP
    name (CLI form, e.g. ``"Sakhir"`` / ``"Imola"``), the already-loaded
    featured-laps DataFrame (used to build the ``driver_number → 3-letter
    code`` lookup so the emitted radio dicts carry ``HAM`` rather than
    ``44``), and the project data root (so the runner can join the
    parquets and the MP3 root from the same anchor as
    :func:`f1_strat_manager.data_cache.get_data_root`).

    On construction the runner:

    1. resolves the GP name to its corpus slug via :func:`resolve_gp_slug`
    2. loads ``radios.parquet`` and ``rcm.parquet`` if they exist (empty
       DataFrame + warning if either is missing, since the simulation should
       degrade gracefully, not crash)
    3. builds the per-GP ``driver_number → 3-letter code`` map from the
       featured laps DataFrame, falling back to ``D{n}`` for any number
       that is not present (which can happen for a reserve driver radio)
    4. loads legacy text and results for the configured Whisper checkpoint
       from the JSON transcript cache
    5. eagerly transcribes every uncached radio when ``eager_transcribe``
       is True, lazily loading Whisper only if at least one row is
       actually missing: a fully-warm cache pays zero Whisper cost

    The public API is :meth:`radios_for_lap`, which returns
    ``(radio_dicts, rcm_dicts)`` for the requested lap shaped exactly the
    way the orchestrator's ``_to_radio_message`` / ``_to_rcm_event``
    coercers expect. The CLI loop assigns those lists straight onto
    ``RaceState.radio_msgs`` / ``RaceState.rcm_events`` and the rest of
    the multi-agent stack does not need to know the corpus is involved.
    """

    year:                  int
    gp_name:               str
    laps_df:               pd.DataFrame
    data_root:             Path
    transcript_cache_dir:  Optional[Path] = None
    whisper_model_name:    str            = "turbo"
    eager_transcribe:      bool           = True
    disable_transcription: bool           = False
    playback_driver: str | None = None

    # Populated in __post_init__
    slug:         str           = field(init=False)
    radios_df:    pd.DataFrame  = field(init=False)
    rcm_df:       pd.DataFrame  = field(init=False)
    audio_root:   Path          = field(init=False)
    transcripts:  dict          = field(init=False)
    _driver_code: dict          = field(init=False)
    _cache_path:  Path          = field(init=False)
    _pending_transcripts: dict[str, dict] = field(init=False, default_factory=dict)
    _latest_radio_lap: int = field(init=False, default=0)
    _radio_retries: set[int] = field(init=False, default_factory=set)

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def __post_init__(self) -> None:
        """Resolve paths, load the parquets, build the driver map, transcribe.

        The full constructor flow is sequential and intentionally
        non-parallel: the driver map needs the slug, the cache load
        needs the audio root, and the transcription pass needs the
        cache. Each step logs at INFO so the simulation startup
        produces a single readable trace instead of a wall of debug
        output, and exceptions during the I/O steps are caught and
        downgraded to warnings + empty frames so a missing GP cannot
        crash the CLI before the race even starts.
        """
        self.slug = resolve_gp_slug(self.gp_name)

        processed_dir   = self.data_root / "processed" / "race_radios" / str(self.year) / self.slug
        self.audio_root = self.data_root / "raw" / "radio_audio"

        self.radios_df = self._load_radios_parquet(processed_dir / "radios.parquet")
        self.rcm_df    = self._load_rcm_parquet(processed_dir / "rcm.parquet")

        self._driver_code = self._build_driver_code_map(self.laps_df, self.gp_name)

        self._cache_path = self._resolve_cache_path()
        self.transcripts = read_transcripts(
            self._cache_path, self.year, self.slug, model=self.whisper_model_name
        )
        self._on_arrival = os.getenv("F1_STRAT_RADIO_MODE") == "on-arrival"
        if not self.radios_df.empty:
            self.radios_df["audio_path"] = [
                radio_key(row, self.year, self.slug) or None
                for row in self.radios_df.to_dict("records")
            ]

        self._radio_cutoffs = pd.Series(dtype="timedelta64[ns]")
        self._eligible_radio_laps = self._radio_eligibility()
        self._delivery_laps = pd.Series(
            {index: self._delivery_lap(index) for index in self._eligible_radio_laps},
            index=self.radios_df.index,
            dtype="Int64",
        )
        self._rcm_schedule = self._schedule_rcm()

        if self.eager_transcribe:
            self.prepare_transcripts()

    def _radio_eligibility(self) -> dict[int, pd.Index]:
        """Gate team radio on the sender finishing its lap in session time.

        OpenF1 labels a message by the sender's lap. The raw timing tables
        lack a reliable UTC origin. Use the first finish for CLI decisions,
        and the viewer driver's lap start for Arcade. RCM uses its own clock.
        """
        from src.f1_strat_manager.data_cache import race_folder

        rows = self.radios_df
        if rows.empty:
            return {}
        raw = self.data_root / "raw" / str(self.year)
        folder = race_folder(self.year, self.gp_name)
        path = raw / folder / "laps.parquet"
        if not path.is_file():
            path = raw / folder.replace("_", " ") / "laps.parquet"
        has_raw_laps = path.is_file()
        laps = pd.read_parquet(path) if has_raw_laps else self.laps_df
        cutoff_column = "LapStartTime" if self.playback_driver else "Time"
        cutoff_laps = laps
        if self.playback_driver and "Driver" in laps:
            cutoff_laps = laps.loc[laps["Driver"] == self.playback_driver]
        if (
            has_raw_laps
            and {"Driver", "LapNumber", cutoff_column}.issubset(laps)
            and pd.api.types.is_timedelta64_dtype(laps[cutoff_column])
        ):
            cutoffs = cutoff_laps.groupby("LapNumber")[cutoff_column].min()
            self._radio_cutoffs = cutoffs.dropna().sort_index()
        if not has_raw_laps or "date" not in rows or not {"DriverNumber", "Time", "LapNumber"}.issubset(laps):
            if "GP_Name" in laps:
                gp = resolve_gp_key(laps["GP_Name"].dropna().unique(), self.gp_name)
                laps = laps.loc[laps["GP_Name"] == gp]
            if "Year" in laps:
                laps = laps.loc[laps["Year"] == self.year]
            if self.playback_driver and "Driver" in laps:
                laps = laps.loc[laps["Driver"] == self.playback_driver]
            known_laps = pd.Index(laps.get("LapNumber", ())).dropna().unique().sort_values()
            return {
                index: pd.Index([lap, *known_laps[known_laps > lap]])
                for index, lap in rows["lap_number"].dropna().items()
            }

        cutoffs = self._radio_cutoffs
        if cutoffs.empty or not pd.api.types.is_timedelta64_dtype(laps["Time"]):
            return {}
        laps["DriverNumber"] = pd.to_numeric(laps.DriverNumber, errors="coerce")
        unique = laps.drop_duplicates(["DriverNumber", "LapNumber"], keep=False)
        finishes = unique.set_index(["DriverNumber", "LapNumber"])["Time"]
        eligible_laps = {}
        for row in rows.itertuples():
            finish = finishes.get((row.driver_number, row.lap_number))
            if pd.isna(finish):
                continue
            eligible = cutoffs[(cutoffs.index >= row.lap_number) & (cutoffs >= finish)]
            eligible_laps[row.Index] = eligible.index
        return eligible_laps

    def radio_readiness(self, audio_path: str | None) -> RadioReadiness:
        """Read the session-time gate, retaining the older ordinal format."""
        entry = self.transcripts.get(audio_path, {})
        lap = entry.get("ready_lap")
        session_ns = entry.get("ready_session_ns")
        return RadioReadiness(
            lap=lap if type(lap) is int and lap > 0 else None,
            session_ns=session_ns if type(session_ns) is int and 0 <= session_ns < 2**63 else None,
            has_session_gate="ready_session_ns" in entry,
        )

    def _delivery_lap(self, index: int) -> int | None:
        eligible = self._eligible_radio_laps[index]
        key = self.radios_df.at[index, "audio_path"]
        ready = self.radio_readiness(key)
        if ready.session_ns is not None:
            elapsed = self._radio_cutoffs
            reached = elapsed.index[elapsed >= pd.Timedelta(ready.session_ns, unit="ns")]
            eligible = eligible.intersection(reached, sort=False)
        elif ready.has_session_gate:
            # An untimed arrival has only a local ordinal. Never use it to
            # unlock text on a different decision clock.
            entry = self.transcripts[key]
            if (
                entry["ready_session_ns"] is not None
                or not self._radio_cutoffs.empty
                or "ready_driver" not in entry
                or entry["ready_driver"] != self.playback_driver
            ):
                return None
        if ready.session_ns is None and ready.lap is not None:
            eligible = eligible[eligible >= ready.lap]
        return int(eligible[0]) if len(eligible) else None

    def prepare_transcripts(self, cancelled: Callable[[], bool] | None = None) -> None:
        """Transcribe uncached audio, or return when transcription is disabled."""
        if not self.disable_transcription and not self._on_arrival and not (cancelled and cancelled()):
            self._transcribe_all(cancelled)

    def _schedule_rcm(self) -> pd.DataFrame:
        if self.rcm_df.empty:
            return self.rcm_df
        laps = self.laps_df
        if "GP_Name" in laps:
            gp = resolve_gp_key(laps["GP_Name"].dropna().unique(), self.gp_name)
            laps = laps.loc[laps["GP_Name"] == gp]
        if "Year" in laps:
            laps = laps.loc[laps["Year"] == self.year]
        cutoffs = decision_times(laps, self.playback_driver)
        rows = self.rcm_df.rename(columns={"lap_number": "lap", "date": "time"})
        labels = pd.to_numeric(rows.get("lap", pd.Series(dtype=float)), errors="coerce").dropna()
        last_lap = max([0, *cutoffs.index, *labels])
        return schedule_rcm(rows, cutoffs, int(last_lap) + 1, allow_untimed_current="time" not in rows)

    def close(self) -> None:
        """Release the parquet DataFrames so the GC can reclaim them.

        Whisper itself is **not** unloaded because the singleton may be
        shared with another runner in the same process; releasing the
        weights here would force the next GP simulation to pay the
        load cost again. Callers that want a hard reset should null
        the module-level singleton themselves.
        """
        self.radios_df = pd.DataFrame()
        self.rcm_df    = pd.DataFrame()
        self._rcm_schedule = pd.DataFrame()

    # ── Public API ───────────────────────────────────────────────────────────

    def total_radios(self) -> int:
        """Return the total number of radio rows for this GP, post-filter.

        Used by the CLI startup banner to print a single ``"Radio
        corpus: 28 radios, 44 RCMs for Sakhir"`` line so the operator
        can sanity-check the corpus size before the simulation starts.
        """
        return int(len(self.radios_df))

    def total_rcms(self) -> int:
        """Return the total number of race-control message rows for this GP."""
        return int(len(self.rcm_df))

    def radios_for_lap(self, lap_number: int) -> tuple[list[dict], list[dict]]:
        """Return ``(radio_dicts, rcm_dicts)`` for the given race lap.

        Returns radio messages and newly visible RCMs for the decision lap.
        The RCM list also carries a bounded prefix for strategy consumers.
        Message rows use the dict shape that
        ``strategy_orchestrator._to_radio_message`` and
        ``strategy_orchestrator._to_rcm_event`` accept. Radios always
        carry a transcript field (empty string when the MP3 was
        missing or transcription failed), so N29 sees a row even when
        the corresponding audio is unavailable; this matches the
        contract the legacy mock generator has been honouring and lets
        the radio agent emit a ``no usable text`` warning instead of
        skipping the lap entirely.

        The return is a fresh list per call so the caller can mutate
        it (the CLI appends optional mock radios on top of the real
        ones) without poisoning the runner's internal state.
        """
        if (
            self._on_arrival
            and not self.disable_transcription
            and lap_number >= self._latest_radio_lap
        ):
            self._recognize_at_lap(lap_number)
            self._latest_radio_lap = lap_number
        if self._pending_transcripts:
            self._save_transcript_cache()
        rows = self.radios_df.loc[self._delivery_laps == lap_number]
        radios = [self._radio_row_to_dict(row) for _, row in rows.iterrows()]

        legacy_cli = self.eager_transcribe and not self.disable_transcription and self.playback_driver is None
        if self._rcm_schedule.empty:
            if legacy_cli:
                offer_rcm_history(self.laps_df, lap_number, self.gp_name, self.year, ())
            return radios, []
        prefix = self._rcm_schedule[self._rcm_schedule["available_lap"] <= lap_number]
        history = tuple(self._rcm_row_to_dict(row) for _, row in prefix.iterrows())
        if legacy_cli:
            offer_rcm_history(self.laps_df, lap_number, self.gp_name, self.year, history)
        rcms = ReplayRCMWindow(history=history)
        for event in history:
            if event["available_lap"] == lap_number:
                row = {key: value for key, value in event.items() if key != "available_lap"}
                rcms.append(ReplayRCMRow(row, history=history))

        return radios, rcms

    def _recognize_at_lap(self, lap_number: int) -> None:
        if self.radios_df.empty:
            return
        due = self._delivery_laps == lap_number
        attempted = set()
        for index in sorted(set(self._delivery_laps.index[due]) | self._radio_retries):
            key = self.radios_df.at[index, "audio_path"]
            entry = self.transcripts.get(key, {})
            if key is None or key in attempted or transcript_is_final(entry):
                continue
            eligible = self._eligible_radio_laps[index]
            if not due.at[index] and self._latest_radio_lap < lap_number:
                # Skipped decisions are a seek, so they cannot trigger a retry.
                next_decision = eligible.searchsorted(self._latest_radio_lap, side="right")
                if next_decision < len(eligible) and eligible[next_decision] < lap_number:
                    self._radio_retries.discard(index)
                    continue
            if lap_number not in eligible:
                continue
            if not due.at[index]:
                if entry.get("status") != "missing_audio" or not (self.audio_root / key).is_file():
                    continue
            attempted.add(key)
            self._transcribe_one(key, ready_lap=lap_number)
            if transcript_is_final(self.transcripts.get(key, {})):
                for match in self.radios_df.index[self.radios_df["audio_path"] == key]:
                    if match in self._eligible_radio_laps:
                        self._delivery_laps.at[match] = self._delivery_lap(match)
                    self._radio_retries.discard(match)
            elif self.transcripts.get(key, {}).get("status") == "missing_audio":
                self._radio_retries.add(index)
            else:
                self._radio_retries.discard(index)

    # ── Loaders ──────────────────────────────────────────────────────────────

    def _load_radios_parquet(self, path: Path) -> pd.DataFrame:
        """Load the radios parquet, returning an empty frame on miss.

        A missing parquet is logged as a warning but never raises
        because the simulation should still be runnable when the
        corpus is partial, e.g. the user is replaying a 2024 GP that
        we have not yet built radios for. The same logic applies to
        the RCM loader; both halves degrade independently.
        """
        if not path.exists():
            logger.warning(
                "Radio parquet not found for %s %d at %s — running without radios",
                self.gp_name, self.year, path,
            )
            return pd.DataFrame()
        df = pd.read_parquet(path)
        logger.info(
            "Loaded %d radio rows for %s %d from %s",
            len(df), self.gp_name, self.year, path,
        )
        return df

    def _load_rcm_parquet(self, path: Path) -> pd.DataFrame:
        """Load the race-control parquet, returning an empty frame on miss."""
        if not path.exists():
            logger.warning(
                "RCM parquet not found for %s %d at %s — running without RCMs",
                self.gp_name, self.year, path,
            )
            return pd.DataFrame()
        df = pd.read_parquet(path)
        logger.info(
            "Loaded %d RCM rows for %s %d from %s",
            len(df), self.gp_name, self.year, path,
        )
        return df

    @staticmethod
    def _build_driver_code_map(laps_df: pd.DataFrame, gp_name: str) -> dict:
        """Return ``{driver_number: 3-letter code}`` for the requested GP.

        The featured-laps parquet stores both fields per row, so the
        per-GP slice is enough to build the lookup. Drops duplicates
        because there is one row per lap and we only need a single
        mapping per driver. Returns an empty dict on any failure
        (missing column, GP not in the parquet, etc.) so the runner
        falls back to the ``D{n}`` synthetic codes downstream.
        """
        try:
            names = set(laps_df["GP_Name"].dropna().astype(str))
            sub = laps_df[laps_df["GP_Name"] == resolve_gp_key(names, gp_name)]
            sub = sub[["DriverNumber", "Driver"]].drop_duplicates()
            return {int(row.DriverNumber): str(row.Driver) for row in sub.itertuples()}
        except Exception as exc:  # noqa: BLE001 — log + degrade gracefully
            logger.warning("Could not build driver code map for %s: %s", gp_name, exc)
            return {}

    # ── Cache layer ──────────────────────────────────────────────────────────

    def _resolve_cache_path(self) -> Path:
        """Return the absolute JSON cache path for this GP's transcripts.

        Defaults to ``{data_root}/processed/radio_nlp/{year}/{slug}/transcripts.json``
        so the cache lives next to the parquet corpus and the directory
        layout matches the rest of the project's processed-data tree.
        ``transcript_cache_dir`` (set via the CLI ``--transcript-cache``
        flag) overrides only the parent directory; the file name and
        per-year/per-slug subtree are always added so a single override
        works for the whole season.
        """
        if self.transcript_cache_dir is not None:
            base = Path(self.transcript_cache_dir)
        else:
            base = self.data_root / "processed" / "radio_nlp"
        return base / str(self.year) / self.slug / "transcripts.json"

    def _save_transcript_cache(self) -> None:
        """Persist pending results independently of replay and retry failed writes."""
        try:
            save_transcripts(self._cache_path, self._pending_transcripts)
        except (OSError, ValueError) as exc:
            logger.warning("Could not save transcript cache (%s)", type(exc).__name__)
            return
        self._pending_transcripts.clear()

    @staticmethod
    def _normalize_audio_path(rel: str) -> str:
        """Return ``rel`` with backslashes converted to forward slashes.

        The parquet stores ``audio_path`` with native path separators
        (backslashes on the Windows build host, forward slashes
        elsewhere). Normalizing both on the read side and on the write
        side of the cache key keeps the JSON cache portable across
        OSes: the file built on Windows still hits in the cache when
        the same parquet is loaded on macOS or Linux.
        """
        return rel.replace("\\", "/")

    # ── Transcription pass ──────────────────────────────────────────────────

    def _transcribe_all(self, cancelled: Callable[[], bool] | None = None) -> None:
        """Transcribe every uncached MP3 referenced by the radio table.

        Iterates the radio rows in their natural (chronological) order,
        skips anything already in :attr:`transcripts`, and calls
        :meth:`_transcribe_one` for the rest. Whisper is loaded only
        when the first uncached row is reached, so a fully-warm cache
        on a re-run pays zero load cost. Saves the cache to disk every
        ``CHECKPOINT_EVERY`` rows so a CTRL-C halfway through a long
        first run does not throw away the work that did finish.
        """
        if self.radios_df.empty:
            return

        CHECKPOINT_EVERY = 10
        n_to_do = sum(
            1 for _, row in self.radios_df.iterrows()
            if row.get("audio_path") is not None
            and not transcript_is_final(self.transcripts.get(row["audio_path"], {}))
        )
        if n_to_do == 0:
            logger.info(
                "Transcript cache fully warm for %s %d (%d rows) — skipping Whisper",
                self.gp_name, self.year, len(self.radios_df),
            )
            return

        logger.info(
            "Transcribing %d uncached radios for %s %d (cache hit on %d) ...",
            n_to_do, self.gp_name, self.year, len(self.radios_df) - n_to_do,
        )

        new_since_save = 0
        for _, row in self.radios_df.iterrows():
            rel = row.get("audio_path")
            if rel is None:
                continue
            key = self._normalize_audio_path(str(rel))
            if transcript_is_final(self.transcripts.get(key, {})):
                continue

            if cancelled and cancelled():
                break
            self._transcribe_one(rel)
            new_since_save += 1
            if new_since_save >= CHECKPOINT_EVERY:
                self._save_transcript_cache()
                new_since_save = 0

        if self._pending_transcripts:
            self._save_transcript_cache()

    def _transcribe_one(self, rel_audio_path: str, *, ready_lap: int | None = None) -> None:
        """Record a private result for one eligible recording."""
        key = self._normalize_audio_path(str(rel_audio_path))
        abs_path = (self.audio_root / key).resolve()
        if not abs_path.is_relative_to(self.audio_root.resolve()):
            logger.warning("Ignoring audio outside the radio directory")
            return
        try:
            entry = _get_whisper(self.whisper_model_name).transcribe(abs_path)
            if not isinstance(entry.get("text"), str):
                raise ValueError("Missing transcript text")
            entry = {**entry, "text": transcript_text(entry)}
            entry.setdefault("status", "ok" if entry["text"] else "unintelligible")
            if ready_lap is not None and transcript_is_final(entry):
                entry["ready_lap"] = ready_lap
                cutoff = self._radio_cutoffs.get(ready_lap)
                entry["ready_session_ns"] = cutoff.value if pd.notna(cutoff) else None
                if entry["ready_session_ns"] is None:
                    entry["ready_driver"] = self.playback_driver
        except Exception as exc:
            status = "transcription_failed"
            if isinstance(exc, FileNotFoundError) and not abs_path.is_file():
                status = "missing_audio"
            logger.warning("Radio transcription %s (%s)", status, type(exc).__name__)
            entry = {"text": "", "status": status, "model": self.whisper_model_name}
        self.transcripts[key] = entry
        self._pending_transcripts[key] = entry

    def _lookup_transcript(self, rel_audio_path) -> str:
        """Return the cached transcript text for one radio row.

        Returns the empty string when the row has no ``audio_path`` or
        the cache key is missing: both cases mean N29 should see a
        row but treat it as having no usable text. Centralised here
        so the row-to-dict converter does not have to repeat the
        normalization + null handling.
        """
        if rel_audio_path is None:
            return ""
        key = self._normalize_audio_path(str(rel_audio_path))
        return transcript_text(self.transcripts.get(key, {}))

    # ── Row-to-dict converters ──────────────────────────────────────────────

    def _driver_code_for(self, driver_number) -> str:
        """Translate a numeric driver number to its 3-letter race code.

        Falls back to ``D{n}`` for any number not in the per-GP map
        (reserve driver, qualy-only entry, parquet schema drift),
        which keeps the orchestrator's coercer happy without raising
        on the corner case. ``UNK`` is reserved for the case where
        the parquet itself has a missing/NaN driver number on a row,
        which is rare but happens for some RCMs.
        """
        if driver_number is None:
            return "UNK"
        try:
            n = int(driver_number)
        except (TypeError, ValueError):
            return "UNK"
        return self._driver_code.get(n, f"D{n}")

    def _radio_row_to_dict(self, row: pd.Series) -> dict:
        """Convert one parquet radio row to the orchestrator-coercible dict.

        Output keys: ``driver`` (3-letter code), ``lap`` (int),
        ``text`` (transcript or empty string), ``timestamp`` (UTC
        Timestamp from the parquet). The orchestrator's
        ``_to_radio_message`` reads exactly these four fields, so the
        runner does not need to emit anything else even though the
        parquet has more columns (session_key, recording_url, ...).
        """
        return {
            "driver":    self._driver_code_for(row.get("driver_number")),
            "lap":       int(row["lap_number"]),
            "text":      self._lookup_transcript(row.get("audio_path")),
            "timestamp": row.get("date"),
        }

    def _rcm_row_to_dict(self, row: pd.Series) -> dict:
        """Convert one parquet RCM row to the orchestrator-coercible dict.

        Output keys mirror what the orchestrator's ``_to_rcm_event``
        coercer reads: ``message``, ``flag``, ``category``, ``lap``,
        ``racing_number`` (mapped from the parquet's ``driver_number``,
        which is NaN for track-wide events) and ``scope``. ``scope``
        is normalised to a string so the coercer's ``str(...)`` cast
        cannot stumble on a NaN sentinel; the parquet stores
        ``"DRIVER"`` / ``"TRACK"`` / ``"SECTOR"`` already, so the
        normalisation is a no-op for well-formed rows.
        """
        racing_number: Optional[int]
        try:
            raw = row.get("driver_number")
            racing_number = int(raw) if pd.notna(raw) else None
        except (TypeError, ValueError):
            racing_number = None

        return {
            "message":       str(row["message"]) if pd.notna(row.get("message")) else "",
            "flag":          str(row["flag"]) if pd.notna(row.get("flag")) else "",
            "category":      str(row["category"]) if pd.notna(row.get("category")) else "",
            "lap":           int(row["lap"]),
            "racing_number": racing_number,
            "scope":         str(row.get("scope") or "") if pd.notna(row.get("scope")) else "",
            "available_lap": int(row["available_lap"]),
        }
