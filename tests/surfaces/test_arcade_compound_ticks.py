"""The replay tick carries observed compound names alongside legacy codes."""

from __future__ import annotations

import json
import pickle
from functools import partial
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("arcade", reason="the arcade replay is an optional surface")

from src.arcade.app import F1ArcadeView  # noqa: E402
from src.arcade.config import DT, STREAM_BROADCAST_EVERY_N_FRAMES  # noqa: E402
from src.arcade.data import FrameData, SessionData, _observed_compound_windows  # noqa: E402
from src.arcade.gaps import RaceGapCalculator  # noqa: E402
from src.arcade.strategy import StrategyState  # noqa: E402
from src.arcade.stream import TelemetryStreamServer  # noqa: E402


def _session() -> SessionData:
    laps = pd.DataFrame(
        [
            ("NOR", 100.06, 110.0, "HARD"),
            ("NOR", 100.00, 100.06, "MEDIUM"),
            ("PIA", 100.00, 100.06, "TEST_UNKNOWN"),
            ("PIA", 100.06, 110.0, "SOFT"),
            ("HAM", 100.06, 110.0, "WET"),
            ("LEC", 100.00, 100.06, None),
        ],
        columns=["Driver", "LapStartTime", "Time", "Compound"],
    )
    for column in ("LapStartTime", "Time"):
        laps[column] = pd.to_timedelta(laps[column], unit="s")

    # The legacy channel can pick later samples by nearest distance in time.
    # Here it already reads HARD at 0.04 s, before NOR's 0.06 s boundary.
    legacy_codes = {"NOR": (1, 2, 2), "PIA": (1, 0, 0), "HAM": (4, 4, 4), "LEC": (1, 1, 1)}
    frames = {
        driver: [
            FrameData(i * DT, 0, 0, 250, 7, 0, 100, 0, 1, i, 0.0, code, 1.0)
            for i, code in enumerate(codes)
        ]
        for driver, codes in legacy_codes.items()
    }
    return SessionData(
        frames_by_driver=frames,
        total_frames=3,
        global_t_min=100.0,
        compound_windows=_observed_compound_windows(laps),
    )


@pytest.fixture
def capture_tick():
    """Use the production tick factory and NDJSON encoder without a window or socket."""
    encoder = TelemetryStreamServer()

    def capture(session: SessionData, *indices: int) -> list[dict]:
        lines: list[bytes] = []

        def broadcast(build):
            line = encoder._encode(build)
            assert line is not None
            lines.append(line)

        view = SimpleNamespace(
            _session=session,
            _driver_main="NOR",
            _driver_rival="PIA",
            _year=session.year,
            _gaps=RaceGapCalculator(session),
            _color_for=lambda driver: (255, 255, 255),
            _stream_server=SimpleNamespace(client_count=lambda: 1, broadcast=broadcast),
            _strategy_state=StrategyState(),
            _broadcast_seq=0,
            _last_broadcast_idx=-1,
            _last_broadcast_clock=-1.0,
            playback_speed=1.0,
            _is_paused=False,
        )
        view._build_arcade_snapshot = partial(F1ArcadeView._build_arcade_snapshot, view)
        for index in indices:
            view._frame_index = float(index)
            view._broadcast_tick = STREAM_BROADCAST_EVERY_N_FRAMES - 1
            F1ArcadeView._broadcast_if_due(view)
        return [json.loads(line)["arcade"] for line in lines]

    return capture


def test_tick_reports_the_current_observation_without_looking_ahead(capture_tick):
    start, before, after, rewound = capture_tick(_session(), 0, 1, 2, 0)

    assert {
        driver: (row["compound"], row["compound_name"]) for driver, row in start["drivers"].items()
    } == {"NOR": (1, "MEDIUM"), "PIA": (1, None), "HAM": (4, None), "LEC": (1, None)}
    assert before["drivers"]["NOR"]["compound"] == 2
    assert before["drivers"]["NOR"]["compound_name"] == "MEDIUM"
    assert after["drivers"]["NOR"]["compound_name"] == "HARD"
    assert after["drivers"]["PIA"]["compound_name"] == "SOFT"
    assert after["drivers"]["HAM"]["compound_name"] == "WET"
    assert rewound["telemetry"]["rewound"] is True
    assert rewound["drivers"] == start["drivers"]


def test_tick_after_cache_round_trip_and_with_a_legacy_pickle(capture_tick):
    session = _session()
    [cached] = capture_tick(pickle.loads(pickle.dumps(session)), 0)
    assert cached["drivers"]["NOR"]["compound_name"] == "MEDIUM"

    session.version = "v18"
    del session.compound_windows
    [legacy] = capture_tick(pickle.loads(pickle.dumps(session)), 0)
    assert legacy["drivers"]["NOR"]["compound"] == 1
    assert all(row["compound_name"] is None for row in legacy["drivers"].values())


def test_exact_lap_boundary_uses_the_new_compound():
    session = SessionData(
        global_t_min=4260.355,
        compound_windows={"NOR": [(4260.355, 4340.395, "SOFT"), (4340.395, 4440.0, "HARD")]},
    )
    assert session.compound_name_at("NOR", 80.04) == "HARD"
