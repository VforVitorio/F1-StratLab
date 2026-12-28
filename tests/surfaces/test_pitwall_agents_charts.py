"""AGENTS chart series, lap history and producer continuity."""

from __future__ import annotations

import pytest

from tests.surfaces.fake_stream_client import FakeStreamClient as _FakeClient
from tests.surfaces.pitwall_agents_fixtures import _host, _latest, _payload


def test_the_plan_timeline_spans_the_race_and_not_the_chart_window():
    """Keep the opening stint when the rolling chart history trims past lap 40."""
    from src.pitwall.agents_view.builder import AgentsViewBuilder
    from src.pitwall.agents_view.history import KEEP_LAPS

    builder = AgentsViewBuilder()
    for lap in range(1, 46):
        latest = _latest(lap)
        latest["compound"] = "MEDIUM" if lap <= 20 else "HARD"
        view = builder.build(_payload(seq=lap, lap=lap, latest=latest), "Connected")

    timeline = view["plan_timeline"]
    assert len(view["history"]["tire"]) == KEEP_LAPS, "the chart store really did trim"
    assert timeline["first_known_lap"] == 1, "and the timeline still starts at lap 1"
    runs = [(s["lo"], s["hi"], s["compound"]) for s in timeline["segments"] if not s["planned"]]
    assert runs == [(1, 20, "MEDIUM"), (21, 45, "HARD")]
    assert timeline["segments"][0]["left_pct"] == 0.0, "lap 1 is the start of the track"


def test_the_two_charts_bound_their_axes_to_what_they_actually_draw():
    """Keep the in-lap and trend inside the tyre axis and share the lap axis and cursor."""
    from src.pitwall.agents_view.charts import build_pace_series, build_tire_series

    rows = [{"lap": lap, "lap_time_s": 81.2, "compound": "MEDIUM"} for lap in range(14, 23)]
    # A real in-lap: about +22 s, and inside the 30-200 s sanity window.
    rows.append({"lap": 23, "lap_time_s": 103.4, "compound": "MEDIUM"})
    tire = build_tire_series(rows, 23, {"laps_to_cliff_p50": 6.0, "laps_to_cliff_p90": 9.0})

    low, high = tire["y_range"]
    plotted = [point[1] for stint in tire["stints"] for point in stint["points"]]
    plotted += [point[1] for point in tire["trend"]]
    assert all(low <= value <= high for value in plotted), (
        f"a plotted point falls outside the axis it is drawn on: {tire['y_range']} vs "
        f"{min(plotted)}..{max(plotted)}"
    )

    pace = build_pace_series({23: {"actual": 81.2, "pred": 81.0}}, tire["x_range"], 23)
    assert pace["x_range"] == tire["x_range"], "the two lap axes are one axis"
    assert pace["current_lap"] == tire["current_lap"] == 23.0

    # Nothing to bound is `None`, not an invented window around no data.
    assert build_tire_series([], None, None)["y_range"] is None


def test_the_pace_chart_says_where_its_prediction_stopped():
    """A missing prediction stops the dashed line while the actual and tyre trend keep moving."""
    from src.pitwall.agents_view.builder import AgentsViewBuilder

    builder = AgentsViewBuilder()
    for lap in range(20, 23):
        builder.build(_payload(seq=lap, lap=lap, latest=_latest(lap)), "Connected")

    # Lap 23 arrives with a lap time and no per-agent block at all.
    stale = builder.build(
        _payload(seq=99, lap=23, latest={"lap_number": 23, "lap_time_s": 81.4}), "Connected"
    )

    pace = stale["charts"]["pace"]
    assert pace["current_lap"] == 23.0
    assert pace["prediction_lap"] == 22.0, "the prediction stopped a lap back"
    assert [lap for lap, _ in pace["actual"]][-1] == 23.0, "and the actual did not"

    # The tyre chart keeps advancing on the same tick, which is why it gets no
    # tag: its trend is observed data.
    tire = stale["charts"]["tire"]
    assert tire["cliff"] is None, "the tyre chart's stale element removes itself"
    assert [lap for lap, _ in tire["trend"]][-1] == 23.0, "its trend is live"

    # And on a healthy tick the two agree, so the renderer draws no tag.
    live = builder.build(_payload(seq=100, lap=24, latest=_latest(24)), "Connected")
    assert live["charts"]["pace"]["prediction_lap"] == live["charts"]["pace"]["current_lap"]


def test_the_history_keeps_the_predictions_the_wire_only_sends_once():
    """`history_tail` strips `per_agent`, so nothing can rebuild them later.

    Two ticks a lap apart: the older lap must keep the prediction it
    carried when it was `latest`, and the tail must not overwrite it with
    the actual-only row it also describes.
    """
    from src.pitwall.host import PitwallHost

    client = _FakeClient(_payload(seq=1, lap=23))
    host = PitwallHost(client, window_count=1)
    host.get_agents_view(-1)

    tail = [{"lap_number": 23, "lap_time_s": 81.234, "tyre_life": 15, "compound": "MEDIUM"}]
    client.latest = _payload(seq=2, lap=24, tail=tail)
    view = host.get_agents_view(1)

    pace = {row["lap"]: row for row in view["history"]["pace"]}
    assert pace[23]["pred"] == 81.0, "the prediction survived the tail describing the same lap"
    assert pace[23]["actual"] == 81.234
    assert 24 in pace, "and the new lap is in"


def test_a_rewind_keeps_the_laps_it_already_observed():
    """A seek can move before the strategy tick catches up. Keep all observed predictions."""
    from src.pitwall.host import PitwallHost

    client = _FakeClient(_payload(seq=1, lap=28))
    host = PitwallHost(client, window_count=1)
    host.get_agents_view(-1)
    for seq, lap in ((2, 29), (3, 30)):
        client.latest = _payload(seq=seq, lap=lap)
        host.get_agents_view(seq - 1)

    # The rewind tick: the clock goes back to 10 while `latest` still lags.
    client.latest = _payload(seq=4, lap=10)
    client.latest["strategy"]["latest"]["lap_number"] = 30
    view = host.get_agents_view(3)

    laps = sorted(row["lap"] for row in view["history"]["pace"])
    assert laps == [28, 29, 30], "nothing observed is thrown away by a seek"


def test_pace_prediction_preceding_first_observation_stays_on_both_axes():
    from src.pitwall.agents_view.builder import AgentsViewBuilder

    builder = AgentsViewBuilder()
    early = dict(_latest(8), lap_time_s=None)
    builder.build(_payload(seq=1, lap=8, latest=early), "Connected")
    charts = builder.build(_payload(seq=2, lap=9), "Connected")["charts"]
    assert charts["pace"]["pred"][0][0] == 8
    assert charts["pace"]["x_range"] == charts["tire"]["x_range"]
    assert charts["pace"]["x_range"][0] <= 8


def test_a_stub_lap_time_never_reaches_a_chart():
    """One value orders of magnitude off flattens the real series to a hairline.

    The TCN emits them on the first laps of a stint, and the guard is the
    30-200 s window both Qt charts apply before plotting anything.
    """
    from src.pitwall.agents_view.charts import build_pace_series, build_tire_series

    pace = build_pace_series({1: {"actual": 4000.0}, 2: {"actual": 81.0}, 3: {"actual": 2.0}})
    tire = build_tire_series(
        [
            {"lap": 1, "lap_time_s": 4000.0, "compound": "MEDIUM"},
            {"lap": 2, "lap_time_s": 81.0, "compound": "MEDIUM"},
        ],
        current_lap=2,
        tire_out=None,
    )

    assert pace["actual"] == [[2.0, 81.0]]
    assert tire["stints"][0]["points"] == [[2.0, 81.0]]


def test_the_compound_change_is_a_break_and_not_a_colour_change_on_one_line():
    """A single line would be drawn through the in-lap and the out-lap.

    Those are neither the same length as each other nor as a racing lap,
    so the segment between them is a straight line through a number that
    never happened. One series per stint is the fix, and the colour break
    is where the compound changed.
    """
    from src.pitwall.agents_view.charts import build_tire_series

    rows = [
        {"lap": 1, "lap_time_s": 81.0, "compound": "MEDIUM"},
        {"lap": 2, "lap_time_s": 81.4, "compound": "MEDIUM"},
        {"lap": 3, "lap_time_s": 83.0, "compound": "HARD"},
        {"lap": 4, "lap_time_s": 82.2, "compound": "HARD"},
    ]

    stints = build_tire_series(rows, current_lap=4, tire_out=None)["stints"]

    assert [stint["compound"] for stint in stints] == ["MEDIUM", "HARD"]
    assert [len(stint["points"]) for stint in stints] == [2, 2]
    assert stints[0]["colour"] != stints[1]["colour"]


def test_a_missing_lap_time_does_not_split_a_stint_and_a_missing_compound_inherits():
    from src.pitwall.agents_view.charts import build_tire_series

    rows = [
        {"lap": 1, "lap_time_s": 81.0, "compound": "SOFT"},
        {"lap": 2, "lap_time_s": None, "compound": "SOFT"},
        {"lap": 3, "lap_time_s": 81.5, "compound": None},
    ]

    stints = build_tire_series(rows, current_lap=3, tire_out=None)["stints"]

    assert len(stints) == 1, "a gap in the measurement is not a pit stop"
    assert stints[0]["compound"] == "SOFT"
    assert [point[0] for point in stints[0]["points"]] == [1.0, 3.0]


def test_the_trend_is_a_three_lap_centred_mean_with_min_periods_one():
    """Heavier smoothing lags visibly over a 30-lap window, which defeats it.

    The edges average over whatever exists so the line starts at the first
    lap rather than at `window // 2`.
    """
    from src.pitwall.agents_view.charts import _rolling_mean

    assert _rolling_mean([1.0, 2.0, 3.0, 10.0]) == pytest.approx([1.5, 2.0, 5.0, 6.5])
    assert _rolling_mean([]) == []
    assert _rolling_mean([7.0]) == [7.0]


def test_the_cliff_band_is_anchored_on_the_current_lap():
    """The percentiles are laps REMAINING, so the band is `lap + p`, not `p`."""
    from src.pitwall.agents_view.charts import build_tire_series

    cliff = build_tire_series(
        [{"lap": 23, "lap_time_s": 81.0, "compound": "MEDIUM"}],
        current_lap=23,
        tire_out={"laps_to_cliff_p10": 4.0, "laps_to_cliff_p50": 6.0, "laps_to_cliff_p90": 9.0},
    )["cliff"]

    assert cliff == {"lo": 27.0, "hi": 32.0, "p50": 29.0}


def test_an_early_stint_projection_suppresses_the_whole_annotation():
    """The MC Dropout samples return tens of thousands of laps on lap 1-3.

    An unreadable band is worse than none, and a zero would be a lap
    number the chart could plot.
    """
    from src.pitwall.agents_view.charts import build_tire_series

    rows = [{"lap": 2, "lap_time_s": 81.0, "compound": "MEDIUM"}]
    absurd = {"laps_to_cliff_p10": 40000.0, "laps_to_cliff_p50": -3.0, "laps_to_cliff_p90": 90000.0}

    assert build_tire_series(rows, current_lap=2, tire_out=absurd)["cliff"] is None
    assert build_tire_series(rows, current_lap=None, tire_out=absurd)["cliff"] is None
    assert build_tire_series(rows, current_lap=2, tire_out=None)["cliff"] is None


def test_the_lap_axis_stops_just_past_the_band_and_not_a_hundred_laps_later():
    """The deliberate deviation from Qt, asserted so it cannot drift back.

    `tire_chart.py` extends the axis by the whole 100-lap horizon whenever
    a band is visible, which on lap 23 runs the axis to 123 and squeezes
    the stint into eight per cent of the width. It fires on every normal
    cliff, not just a bad one.
    """
    from src.pitwall.agents_view.charts import build_tire_series

    series = build_tire_series(
        [{"lap": lap, "lap_time_s": 81.0, "compound": "MEDIUM"} for lap in range(14, 24)],
        current_lap=23,
        tire_out={"laps_to_cliff_p10": 4.0, "laps_to_cliff_p50": 6.0, "laps_to_cliff_p90": 9.0},
    )

    assert series["x_range"] == [13.5, 35.0]


def test_the_pace_series_are_independent_so_a_missing_prediction_draws_nothing():
    """A lap with an actual and no prediction must not pull the dashed line to zero."""
    from src.pitwall.agents_view.charts import build_pace_series

    series = build_pace_series(
        {
            21: {"actual": 81.0},
            22: {"actual": 81.2, "pred": 81.1, "ci_p10": 80.6, "ci_p90": 81.6},
            23: {"pred": 81.3},
        }
    )

    assert series["actual"] == [[21.0, 81.0], [22.0, 81.2]]
    assert series["pred"] == [[22.0, 81.1], [23.0, 81.3]]
    assert series["band"] == [[22.0, 80.6, 81.6]], "a band needs both bounds"


def _other_race_payload(seq: int, lap: int) -> dict:
    """A DIFFERENT race, as a relaunched arcade would send it."""
    payload = _payload(seq=seq, lap=lap, latest=_latest(lap))
    payload["arcade"]["gp_name"] = "Suzuka"
    payload["strategy"]["start"] = {"gp": "Suzuka", "year": 2025, "driver": "NOR"}
    return payload


def test_a_different_race_does_not_inherit_the_last_ones_laps():
    """Measured before the fix: a `Suzuka · 2025` header over Melbourne's
    laps 14-23, with lap 20 reading Melbourne's pace."""
    from src.pitwall.agents_view import AgentsViewBuilder

    builder = AgentsViewBuilder()
    for lap in range(14, 24):
        builder.build(_payload(seq=lap, lap=lap), "Connected")
    melbourne = builder.build(_payload(seq=30, lap=23), "Connected")
    assert len(melbourne["history"]["pace"]) >= 9, "the fixture never accumulated anything"

    suzuka = builder.build(_other_race_payload(seq=1, lap=3), "Connected")
    laps = [row["lap"] for row in suzuka["history"]["pace"]]
    assert laps == [3], f"the new race inherited {laps}"


def test_the_same_race_relaunched_is_a_restart_too():
    """`start` is identical, so only the sequence can tell.

    It cannot be confused with a rewind: `seq` counts messages the producer
    SENT, so within one run it only rises. A rewind moves the frame index and
    must evict nothing - the case the test below pins.
    """
    from src.pitwall.agents_view import AgentsViewBuilder

    builder = AgentsViewBuilder()
    for lap in range(14, 24):
        builder.build(_payload(seq=lap, lap=lap), "Connected")

    relaunched = builder.build(_payload(seq=1, lap=2), "Connected")
    laps = [row["lap"] for row in relaunched["history"]["pace"]]
    assert laps == [2], f"the relaunched run inherited {laps}"


def test_a_rewind_inside_one_run_still_evicts_nothing():
    """The deliberate behaviour this fix must not break.

    The laps ahead of a backwards seek are real, deterministic observations,
    and the predictions among them are broadcast exactly once. A rewind moves
    `frame_index`; the sequence keeps rising, which is what makes the two
    events distinguishable at all.
    """
    from src.pitwall.agents_view import AgentsViewBuilder

    builder = AgentsViewBuilder()
    for lap in range(14, 24):
        builder.build(_payload(seq=lap, lap=lap), "Connected")

    rewound = _payload(seq=99, lap=15)
    rewound["playback"]["frame_index"] = 10
    view = builder.build(rewound, "Connected")
    laps = [row["lap"] for row in view["history"]["pace"]]
    assert max(laps) == 23, f"a rewind evicted the future: {laps}"


def test_the_stale_lap_that_setdefault_would_have_made_permanent():
    """The half of the defect that never self-corrected.

    `seed_from_tail` uses `setdefault` on purpose, so a lap whose only carrier
    in the NEW run is the history tail keeps whatever the DEAD run left there.
    Asserting the VALUE, not the lap count: a store that still holds lap 18
    at Melbourne's 81.18 under a Suzuka header is the actual damage.
    """
    from src.pitwall.agents_view import AgentsViewBuilder

    builder = AgentsViewBuilder()
    for lap in range(14, 24):
        builder.build(_payload(seq=lap, lap=lap), "Connected")

    fresh = _other_race_payload(seq=1, lap=3)
    fresh["strategy"]["history_tail"] = [
        {"lap_number": 18, "lap_time_s": 92.18, "tyre_life": 4, "compound": "MEDIUM"}
    ]
    view = builder.build(fresh, "Connected")
    lap18 = next((row for row in view["history"]["pace"] if row["lap"] == 18), None)
    assert lap18 is not None and lap18["actual"] == 92.18, (
        f"lap 18 kept the dead race's number: {lap18}"
    )


def test_the_pace_chart_paints_the_own_car_in_its_own_team_colour():
    """The actual line follows the main driver's wire colour. The prediction keeps its own."""
    payload = _payload()
    payload["arcade"]["driver_colors"] = {"NOR": [255, 128, 0], "PIA": [255, 128, 0]}

    view = _host(payload).get_agents_view(-1)

    assert view["charts"]["pace"]["actual_colour"] == "#ff8000", (
        "the actual line must be the main driver's team colour from the wire"
    )
    # The prediction is the MODEL's identity, not the car's, so it must not move
    # with the driver. Asserted here rather than in its own test because the
    # thing worth pinning is that the two did not become one colour.
    assert view["charts"]["pace"]["pred_colour"] != "#ff8000"


def test_the_pace_chart_degrades_when_the_wire_has_no_colour_for_the_car():
    """Missing driver or map data falls back to the same neutral chart colour."""
    from src.pitwall.agents_view.charts import ACTUAL_COLOUR

    absent = _payload()
    absent["arcade"]["driver_colors"] = {"PIA": [255, 128, 0]}
    empty = _payload()
    empty["arcade"]["driver_colors"] = {}

    for name, payload in (("driver absent", absent), ("empty map", empty), ("no key", _payload())):
        colour = _host(payload).get_agents_view(-1)["charts"]["pace"]["actual_colour"]
        assert colour == ACTUAL_COLOUR, f"{name} must degrade, not raise or invent: {colour}"


def test_every_rolling_per_lap_store_is_trimmed():
    """The trim iterates a hardcoded tuple, so a new store is silently unbounded.

    Introspected rather than listed, so the NEXT store cannot be forgotten
    either. `_compound_by_lap` is the one named exception and it is exempt for a
    reason the class docstring gives: the PLAN lane draws the whole race, so a
    lap-1 stint must still be describable on lap 57.
    """
    from src.pitwall.agents_view.history import KEEP_LAPS, LapHistory

    history = LapHistory()
    for lap in range(1, KEEP_LAPS + 11):
        history.ingest_latest(
            {
                "lap_number": lap,
                "lap_time_s": 81.0,
                "compound": "MEDIUM",
            }
        )

    rolling = {
        name: store
        for name, store in vars(history).items()
        if isinstance(store, dict) and store and all(isinstance(key, int) for key in store)
    }
    assert len(rolling) >= 3, f"the introspection found no stores to check: {list(rolling)}"
    for name, store in rolling.items():
        if name == "_compound_by_lap":
            assert len(store) > KEEP_LAPS, "the compound map is deliberately unbounded"
            continue
        assert set(store) == set(range(11, KEEP_LAPS + 11)), (
            f"{name} did not retain exactly the newest {KEEP_LAPS} laps: {sorted(store)}"
        )
