"""AGENTS strategy call, scenario scores, plan, contingencies and pit exit."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.surfaces.pitwall_agents_fixtures import (
    HOSTILE_TEXT,
    _host,
    _latest,
    _payload,
    plain_text,
)


def test_the_plan_timeline_invents_nothing_it_was_not_told():
    """An unknown span is empty, an unknown compound is neutral and a nameless stop is a marker."""
    from src.arcade.palette import TEXT_TERTIARY, hex_str
    from src.pitwall.agents_view.timeline import build_plan_timeline

    # No `total_laps`: an empty track, and no division by a zero span.
    empty = build_plan_timeline([], None, {}, None, None, "#f59e0b", "Pit plan pending")
    assert empty == {
        "total_laps": 0,
        "first_known_lap": None,
        "segments": [],
        "pit_lap": None,
        "pit_pct": None,
        "cliff": None,
        "current_lap": None,
        "current_pct": None,
        "caption": "Pit plan pending",
        "empty_state": None,
    }

    # An unknown compound: neutral, and it says so by carrying no name.
    unknown = build_plan_timeline(
        [{"lo": 1, "hi": 5, "compound": None}], None, {"total_laps": 57}, 5, None, "#f59e0b", "x"
    )
    assert unknown["segments"][0]["compound"] is None
    assert unknown["segments"][0]["colour"] == hex_str(TEXT_TERTIARY)

    # A stop with no compound: no hollow bar. A planned stint the producer
    # never named would be a claim the window made up.
    nameless = build_plan_timeline(
        [], {"pit_lap_target": 24}, {"total_laps": 57}, 23, None, "#f59e0b", "x"
    )
    assert [s for s in nameless["segments"] if s["planned"]] == []
    assert nameless["pit_lap"] == 24, "the marker still shows; only the bar is withheld"


def test_no_llm_plan_timeline_explains_why_no_future_stint_is_drawn():
    """The deterministic profile has no pit forecast, not a missing-data failure."""
    from src.pitwall.agents_view.timeline import build_plan_timeline

    timeline = build_plan_timeline(
        [{"lo": 1, "hi": 23, "compound": "MEDIUM"}],
        {"pit_lap_target": None, "compound_next": None},
        {"total_laps": 57},
        23,
        None,
        "#f59e0b",
        "stint continues · no pit window yet",
        no_llm=True,
    )

    assert timeline["empty_state"] == "No future pit plan in deterministic mode"
    assert all(not segment["planned"] for segment in timeline["segments"])

    llm_timeline = build_plan_timeline(
        [],
        {"pit_lap_target": None, "compound_next": None},
        {"total_laps": 57},
        23,
        None,
        "#f59e0b",
        "Pit plan pending",
    )
    assert llm_timeline["empty_state"] is None


def test_agents_view_uses_the_run_profile_for_the_plan_empty_state():
    latest = _latest()
    latest["pit_lap_target"] = None
    latest["compound_next"] = None
    payload = _payload(latest=latest)
    payload["strategy"]["start"]["no_llm"] = True

    timeline = _host(payload).get_agents_view(-1)["plan_timeline"]

    assert timeline["empty_state"] == "No future pit plan in deterministic mode"


def test_the_last_lap_lands_on_the_flag():
    """Lap 57 reaches the end of the track and a single-lap stint has visible width."""
    from src.pitwall.agents_view.timeline import build_plan_timeline

    view = build_plan_timeline(
        [{"lo": 1, "hi": 57, "compound": "HARD"}], None, {"total_laps": 57}, 57, None, "#f59e0b", ""
    )

    assert view["current_pct"] == 100.0
    assert view["segments"][0]["left_pct"] == 0.0
    assert view["segments"][0]["width_pct"] == 100.0

    one_lap = build_plan_timeline(
        [{"lo": 30, "hi": 30, "compound": "SOFT"}],
        None,
        {"total_laps": 57},
        30,
        None,
        "#f59e0b",
        "",
    )
    assert one_lap["segments"][0]["width_pct"] > 0, "a one-lap stint is still a bar"


def test_the_narrative_is_cut_at_a_sentence_and_never_mid_number():
    """The preview preserves decimals, an FIA article citation and ambiguous sentence breaks."""
    from src.pitwall.agents_view.decision import first_sentence

    assert first_sentence("the undercut window against RUS opens now") == (
        "the undercut window against RUS opens now"
    )
    assert first_sentence("Confidence is 0.58 here. The gap to RUS is 1.4 s.") == (
        "Confidence is 0.58 here."
    )
    assert first_sentence("Pitting now costs 22.4 s. Staying out risks the cliff.") == (
        "Pitting now costs 22.4 s."
    )
    # The abbreviation. Splitting here is what produced `Art.`
    assert first_sentence("Art. 30.5(m) requires two dry specifications. We have not.") == (
        "Art. 30.5(m) requires two dry specifications."
    )
    # A digit opening the next sentence: not split, on purpose.
    assert first_sentence("The delta is -0.204 s. 71% of runs prefer PIT_NOW.") == (
        "The delta is -0.204 s. 71% of runs prefer PIT_NOW."
    )
    # One word before the stop is not a sentence.
    assert first_sentence("Ok. Then we box.") == "Ok. Then we box."
    assert first_sentence("") == ""
    assert first_sentence(None) == ""


def test_the_memory_block_is_reachable_only_on_the_lap_the_call_moved():
    """A changed lap shows its memory in the WHY popup. A held call shows only reasoning."""
    from src.pitwall.agents_view.decision import build_orchestrator

    changed = build_orchestrator(_latest())
    quiet = build_orchestrator({**_latest(), "plan_changed": False})

    titles = [section["title"] for section in changed["why_detail"]["sections"]]
    assert titles == ["Reasoning", "Why this call changed"]
    assert [s["title"] for s in quiet["why_detail"]["sections"]] == ["Reasoning"]
    assert build_orchestrator(None)["why_detail"] is None, "nothing to open before the first call"


def test_plan_keeps_a_typed_compound_and_literal_target():
    from src.pitwall.agents_view.decision import build_orchestrator

    caption = build_orchestrator(
        {
            "action": "PIT_NOW",
            "confidence": 0.7,
            "pit_lap_target": 24,
            "compound_next": "HARD",
            "undercut_target": HOSTILE_TEXT,
        }
    )["plan"]

    assert plain_text(caption) == f"Pit: L24 · Next: HARD · UCUT: {HOSTILE_TEXT}"
    assert [part["kind"] for part in caption if isinstance(part, dict)] == ["pill"]


def test_orchestrator_view_uses_semantic_action_colour_and_keeps_decision_fields():
    view = _host(_payload()).get_agents_view(-1)["orchestrator"]

    assert view["action"] == "PIT NOW"
    assert view["action_colour"] == "#a78bfa"
    assert view["confidence_text"] == "71%"
    assert view["confidence_colour"] == "#10b981", "0.71 is over the 0.66 green tier"
    assert view["pace"] == "Pace: PUSH"
    # Text colour, not DANGER: a posture is a setting somebody chose (#964).
    assert view["pace_colour"] == "#d1d5db"
    assert view["risk"] == "Risk: AGGRESSIVE"
    assert view["risk_colour"] == "#d1d5db"
    assert plain_text(view["plan"]) == "Pit: L24 · Next: HARD · UCUT: RUS"


def test_missing_confidence_is_distinct_from_an_explicit_zero():
    from src.pitwall.agents_view.decision import build_orchestrator

    latest = {"lap_number": 23, "action": "PIT_NOW", "plan_changed": True}
    previous = {"lap_number": 22, "action": "STAY_OUT"}
    missing = build_orchestrator(latest, [previous])
    assert missing["confidence_text"] == "--"
    assert missing["confidence"] is None
    assert missing["changed"] == "was STAY OUT · L22"
    zero = build_orchestrator(dict(latest, confidence=0), [dict(previous, confidence=0)])
    assert zero["confidence_text"] == "0%"
    assert zero["changed"] == "was STAY OUT (0.00) · L22"


@pytest.mark.parametrize("lap", [23.0, "23", None, True])
def test_previous_call_never_quotes_the_current_lap(lap):
    from src.pitwall.agents_view.decision import build_orchestrator

    latest = {"lap_number": lap, "action": "PIT_NOW", "plan_changed": True}
    assert build_orchestrator(latest, [{"lap_number": 23, "action": "PIT_NOW"}])["changed"] == ""


def test_the_lap_the_call_moves_says_what_it_moved_from():
    """A change refers to the latest earlier decision even when the tail contains this lap."""
    from src.pitwall.agents_view.decision import build_orchestrator

    tail = [
        {"lap_number": 21, "action": "STAY_OUT", "confidence": 0.61},
        {"lap_number": 22, "action": "STAY_OUT", "confidence": 0.58},
        {"lap_number": 23, "action": "PIT_NOW", "confidence": 0.71},
    ]
    moved = {"action": "PIT_NOW", "confidence": 0.71, "lap_number": 23, "plan_changed": True}
    assert build_orchestrator(moved, tail)["changed"] == "was STAY OUT (0.58) · L22"

    held = dict(moved, plan_changed=False)
    assert build_orchestrator(held, tail)["changed"] == "", (
        "a held call is not a change, and a chip on every lap is wallpaper"
    )
    assert build_orchestrator(moved, None)["changed"] == "", "no history, no claim about one"
    first = {"action": "STAY_OUT", "lap_number": 1, "plan_changed": True}
    assert build_orchestrator(first, [{"lap_number": 1, "action": "STAY_OUT"}])["changed"] == "", (
        "the tail's newest entry is THIS lap; the first lap of a race has no previous call"
    )


def test_no_posture_wears_the_alarm_colour():
    """Pace and risk are chosen postures, including unknown values, and must avoid alarm red."""
    from src.pitwall.agents_view.decision import _PACE_COLOURS, _RISK_COLOURS, build_orchestrator

    danger = "#ef4444"
    for mode in (*_PACE_COLOURS, "SOMETHING_NEW"):
        built = build_orchestrator({"action": "STAY_OUT", "pace_mode": mode})
        assert built["pace_colour"] != danger, f"pace {mode} wears the alarm colour"
    for posture in (*_RISK_COLOURS, "SOMETHING_NEW"):
        built = build_orchestrator({"action": "STAY_OUT", "risk_posture": posture})
        assert built["risk_colour"] != danger, f"risk {posture} wears the alarm colour"


def test_the_confidence_tiers_are_the_three_qt_paints():
    from src.pitwall.agents_view.decision import build_orchestrator

    tiers = {
        conf: build_orchestrator({"confidence": conf})["confidence_colour"]
        for conf in (0.0, 0.32, 0.33, 0.65, 0.66, 1.0)
    }

    assert tiers == {
        0.0: "#ef4444",
        0.32: "#ef4444",
        0.33: "#f59e0b",
        0.65: "#f59e0b",
        0.66: "#10b981",
        1.0: "#10b981",
    }


def test_an_empty_plan_on_stay_out_says_the_stint_continues():
    """Three "--" chips read as noise; the orchestrator leaves them blank on purpose."""
    from src.pitwall.agents_view.decision import build_orchestrator

    stay = build_orchestrator({"action": "STAY_OUT", "confidence": 0.5})
    other = build_orchestrator({"action": "UNDERCUT", "confidence": 0.5})
    idle = build_orchestrator(None)

    assert stay["plan"] == "stint continues · no pit window yet"
    assert other["plan"] == "Pit plan pending"
    assert idle["plan"] == "Pit: -- · Next: -- · UCUT: --"
    assert idle["action"] == "--"


def test_the_window_renders_no_guardrail_line_because_nothing_can_fill_it():
    """The retired guardrail line must stay absent even when no-LLM publishes a real reason."""
    from src.pitwall.agents_view.decision import build_orchestrator

    supplied = build_orchestrator({"action": "STAY_OUT", "guardrail_reason": "min stint"})
    idle = build_orchestrator(None)

    assert "guardrail" not in supplied, "the view must not carry a line no producer can fill"
    assert "guardrail" not in idle
    assert "min stint" not in str(supplied), "and nothing may smuggle the reason into another field"


def test_the_scenario_bars_normalise_across_scores_that_are_all_negative():
    """The Monte Carlo scores are gains against STAY_OUT and are frequently all negative.

    Shifting by the minimum before scaling is what keeps the widths valid.
    Get it wrong and the winner is whichever row happens to be least
    negative in absolute terms, which is a different scenario.
    """
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {
        row["key"]: row
        for row in build_scenarios(
            {"STAY_OUT": -0.90, "PIT_NOW": -0.10, "UNDERCUT": -0.50, "OVERCUT": -1.30}
        )
    }

    assert rows["PIT_NOW"]["fill"] == 1.0 and rows["PIT_NOW"]["is_winner"]
    # The worst SCORED candidate keeps a floor rather than vanishing (#963);
    # what it may not do is draw the same bar as a scenario nobody scored.
    assert rows["OVERCUT"]["fill"] == 0.06
    assert rows["UNDERCUT"]["fill"] == pytest.approx((-0.50 + 1.30) / 1.20)
    assert rows["STAY_OUT"]["score"] == "-0.90"
    assert rows["PIT_NOW"]["bar_colour"] == "#a78bfa", "the winner is the accent"
    assert rows["STAY_OUT"]["bar_colour"] == "#d1d5db"

    # The renderer consumes percentages rather than fractions.
    assert rows["PIT_NOW"]["fill_pct"] == 100.0, "the winner fills the bar, in percent"
    assert rows["OVERCUT"]["fill_pct"] == 6.0
    assert rows["UNDERCUT"]["fill_pct"] == pytest.approx(66.7, abs=0.05)
    for row in rows.values():
        assert row["fill_pct"] == pytest.approx(row["fill"] * 100, abs=0.05), (
            "the two fields must agree; they are one number in two units"
        )


def test_a_scenario_the_orchestrator_did_not_score_draws_nothing_and_prints_dashes():
    """Absent is not zero, and an empty bar with `--` is how the Qt row says so."""
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {row["key"]: row for row in build_scenarios({"PIT_NOW": 0.7, "STAY_OUT": 0.2})}

    assert rows["OVERCUT"]["score"] == "--"
    assert rows["OVERCUT"]["fill"] == 0.0
    assert rows["OVERCUT"]["is_winner"] is False
    assert [row["key"] for row in build_scenarios(None)] == [
        "STAY_OUT",
        "PIT_NOW",
        "UNDERCUT",
        "OVERCUT",
    ], "all four rows exist even with no scores at all"


def test_a_scored_last_place_is_distinguishable_from_a_scenario_nobody_scored():
    """The worst scored scenario draws visible ink while an unscored row stays empty."""
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {row["key"]: row for row in build_scenarios({"PIT_NOW": 0.71, "STAY_OUT": 0.29})}
    scored_last, never_scored = rows["STAY_OUT"], rows["UNDERCUT"]

    assert scored_last["is_scored"] and not never_scored["is_scored"]
    assert scored_last["fill_pct"] > never_scored["fill_pct"], (
        "a candidate the simulation scored must draw ink a candidate it never considered does not"
    )
    assert scored_last["score"] == "+0.29" and never_scored["score"] == "--"


def test_an_unenacted_winner_loses_the_crown_and_says_so():
    """An overruled Monte Carlo winner keeps its full score bar but loses the enacted highlight."""
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {
        row["key"]: row
        for row in build_scenarios({"PIT_NOW": 0.71, "STAY_OUT": 0.29}, enacted_action="STAY_OUT")
    }

    assert rows["PIT_NOW"]["is_winner"], "the simulation's preference is still reported honestly"
    assert rows["PIT_NOW"]["fill_pct"] == 100.0, "and it keeps the width it earned"
    # `NOT TAKEN`, not `VETOED`: a veto names a mechanism this code cannot
    # see. `guardrail_reason` reaches the window from no producer (#974) and
    # the enacted action can differ because the synthesis chose otherwise.
    assert rows["PIT_NOW"]["note"] == "NOT TAKEN"
    assert not rows["PIT_NOW"]["is_enacted"]
    assert rows["STAY_OUT"]["is_enacted"], "the call the orchestrator published takes the highlight"
    assert rows["STAY_OUT"]["label_colour"] == "#a78bfa"
    assert rows["PIT_NOW"]["label_colour"] != "#a78bfa", "the vetoed plan loses the regalia"


def test_an_action_outside_the_four_scenarios_crowns_none_of_them():
    """An ALERT can leave a simulation winner without an enacted scenario."""
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {
        row["key"]: row
        for row in build_scenarios({"PIT_NOW": 0.71, "STAY_OUT": 0.29}, enacted_action="ALERT")
    }
    assert not any(row["is_enacted"] for row in rows.values()), (
        "no scenario was enacted, so no row may wear the crown"
    )
    assert rows["PIT_NOW"]["is_winner"] and rows["PIT_NOW"]["note"] == "NOT TAKEN"


def test_a_tie_has_no_winner_and_invents_no_veto():
    """A tie draws two full bars and highlights just the enacted action."""
    from src.pitwall.agents_view.decision import build_scenarios

    rows = {
        row["key"]: row
        for row in build_scenarios({"PIT_NOW": 0.5, "STAY_OUT": 0.5}, enacted_action="STAY_OUT")
    }
    assert not any(row["is_winner"] for row in rows.values()), "a tie has no winner"
    assert all(row["note"] == "" for row in rows.values()), "and nothing to mark as not taken"
    assert rows["PIT_NOW"]["fill_pct"] == rows["STAY_OUT"]["fill_pct"] == 100.0, (
        "joint best draws joint full, not joint floor"
    )
    assert rows["STAY_OUT"]["is_enacted"], "the published action still takes the highlight"


def test_with_no_veto_the_winner_keeps_the_crown_and_nothing_is_marked():
    """The unvetoed path is the common one and must be untouched by #962."""
    from src.pitwall.agents_view.decision import build_scenarios

    scores = {"PIT_NOW": 0.71, "STAY_OUT": 0.29}
    for action in ("PIT_NOW", None):
        rows = {row["key"]: row for row in build_scenarios(scores, enacted_action=action)}
        assert rows["PIT_NOW"]["is_enacted"] and rows["PIT_NOW"]["label_colour"] == "#a78bfa"
        assert all(row["note"] == "" for row in rows.values()), (
            f"nothing is vetoed when the enacted action is {action!r}"
        )


def test_the_action_badge_comes_from_classify_action_and_is_not_a_second_table():
    """A hand-copied twin of that table lived in theme.py until 2026-08-01 and drifted."""
    from src.arcade.strategy import classify_action
    from src.pitwall.agents_view.decision import build_orchestrator

    for action in ("STAY_OUT", "PIT_NOW", "UNDERCUT", "OVERCUT", "DNF", "SOMETHING_NEW"):
        colour, label = classify_action(action)
        view = build_orchestrator({"action": action, "confidence": 0.5})
        assert view["action"] == label
        assert view["action_colour"] == "#{:02x}{:02x}{:02x}".format(*colour)


def test_pit_now_badge_uses_action_identity_not_alarm_colour():
    from src.arcade.palette import ACCENT, DANGER, hex_str
    from src.arcade.strategy import classify_action
    from src.pitwall.agents_view.decision import build_orchestrator

    colour, label = classify_action("PIT_NOW")
    view = build_orchestrator({"action": "PIT_NOW", "confidence": 0.71})

    assert colour == ACCENT
    assert colour != DANGER
    assert label == "PIT NOW"
    assert view["action_colour"] == hex_str(ACCENT)


def test_a_contingency_reaches_the_window_with_the_orchestrators_own_action_label():
    """`PIT_NOW` on the wire must read `PIT NOW` on the glass, as the badge does.

    Through `classify_action`, never a hand-written table: a second copy of the
    action labels is the twin this file's own module docstring warns about. The
    COLOUR is deliberately not taken from it - a branch that is not happening
    must not wear the live call's identity.
    """
    view = _host(_payload()).get_agents_view(-1)
    rows = view["contingencies"]["rows"]

    assert len(rows) == 2, f"the fixture's two branches must both arrive: {rows}"
    assert rows[0]["switch_to"] == "PIT NOW", (
        f"the wire's enum must reach the glass as the orchestrator's own label: {rows[0]}"
    )
    assert rows[1]["switch_to"] == "STAY OUT"
    assert rows[0]["priority"] == "HIGH"
    # Producer order, not sorted: the orchestrator owns the ordering signal.
    assert [row["priority"] for row in rows] == ["HIGH", "MEDIUM"]
    assert view["contingencies"]["empty"] is None, "rows and an empty sentence cannot coexist"
    assert view["contingencies"]["risks"] == [
        "rejoin into traffic",
        "the cliff arrives before the stop",
    ], "the risks reach the body as plain lines, not as a popup"


def test_a_contingency_reaches_the_window_as_text_and_never_as_markup():
    """LLM free text, rendered as a React text node, so nothing is escaped here.

    Both halves matter and each catches the opposite mistake. Escaping in the
    builder would put the characters `&lt;img` on the glass; a
    `dangerouslySetInnerHTML` in the card would execute the tag. The card is
    checked as SOURCE because no Python test can see the TSX.
    """
    hostile = _latest()
    hostile["contingencies"] = [
        {
            "trigger": HOSTILE_TEXT,
            "switch_to": "PIT_NOW",
            "priority": "HIGH",
            "rationale": HOSTILE_TEXT,
        }
    ]
    hostile["key_risks"] = [HOSTILE_TEXT]

    row = _host(_payload(latest=hostile)).get_agents_view(-1)["contingencies"]["rows"][0]

    assert "<img" in row["trigger"], "the text arrives verbatim, as data"
    assert "&lt;" not in row["trigger"], (
        "escaped here it would render as the characters &lt;img on the glass"
    )
    assert "&lt;" not in row["rationale"]

    card = (
        Path(__file__).resolve().parents[2]
        / "src/pitwall/ui/src/features/agents/ContingenciesCard.tsx"
    ).read_text("utf-8")
    assert "dangerouslySetInnerHTML" not in card, (
        "the card renders text nodes; raw HTML here would execute what the LLM wrote"
    )


def test_two_kinds_of_empty_are_two_different_sentences():
    """No call at all and a call that planned no branches are different facts.

    The no-LLM profile emits `contingencies=[]` by construction, so the second is
    routine rather than an error. Both branches carry the SAME key set, which is
    the house empty-state rule: a renderer must never have to test for a missing
    key.
    """
    no_call = _host(_payload(latest={})).get_agents_view(-1)["contingencies"]
    no_branches = _latest()
    no_branches["contingencies"] = []
    no_branches["key_risks"] = []
    planned_none = _host(_payload(latest=no_branches)).get_agents_view(-1)["contingencies"]

    assert set(no_call) == set(planned_none) == {"rows", "risks", "empty"}
    assert no_call["rows"] == planned_none["rows"] == []
    assert no_call["empty"] and planned_none["empty"], "both branches say something"
    assert no_call["empty"] != planned_none["empty"], (
        f"one sentence for two facts: {no_call['empty']!r}"
    )
    assert planned_none["risks"] == [], "no risks means no block, not an empty heading"


def _rejoin_payload(**over):
    block = {
        "slot": 3,
        "from_position": 1,
        "band": 0,
        "ahead": {"driver": "VER", "gap_s": -4.5},
        "behind": {"driver": "RUS", "gap_s": 4.1},
        "rivals_used": 16,
    }
    block.update(over)
    return block


def test_the_pit_exit_card_stays_up_on_a_stay_out_lap():
    """Show the hypothetical slot on STAY OUT with the qualifier 'if we box now'."""
    from src.pitwall.agents_view.decision import build_pit_exit

    view = build_pit_exit({"action": "STAY_OUT", "pit_exit": _rejoin_payload()})

    assert view["state"] == "ready", f"the card idled on a stay-out lap: {view}"
    assert view["qualifier"] == "if we box now"
    assert view["headline"] == "P1 → P3"


def test_the_pit_exit_card_says_why_it_has_nothing_to_show():
    """Explain unavailable rejoin data without a placeholder that looks like a position."""
    from src.pitwall.agents_view.decision import build_pit_exit

    states = {
        "no call": build_pit_exit(None),
        "alert": build_pit_exit({"action": "ALERT", "pit_exit": _rejoin_payload()}),
        "legacy": build_pit_exit({"action": "STAY_OUT"}),
        "neutralised": build_pit_exit(
            {"action": "PIT_NOW", "pit_exit": _rejoin_payload()}, "SAFETY CAR"
        ),
    }

    for name, view in states.items():
        assert view["state"] == "idle", f"{name} rendered as data: {view}"
        assert view["note"].strip(), f"{name} idled without saying why"
        assert "headline" not in view, f"{name} carried a position anyway: {view}"

    assert len({v["note"] for v in states.values()}) >= 3, (
        f"the absences have to read differently: {[v['note'] for v in states.values()]}"
    )


def test_the_band_only_appears_when_the_draws_disagree():
    """A ±0 on seven laps in ten teaches the eye to skip the ±2 that matters."""
    from src.pitwall.agents_view.decision import build_pit_exit

    firm = build_pit_exit({"action": "PIT_NOW", "pit_exit": _rejoin_payload(band=0)})
    spread = build_pit_exit({"action": "PIT_NOW", "pit_exit": _rejoin_payload(band=2)})

    assert firm["band"] == "", f"a settled slot draws no band: {firm}"
    assert spread["band"] == "±2"


def test_a_missing_neighbour_is_absent_rather_than_a_zero():
    """Rejoining into the lead has no car ahead, and 0.0 s is a real gap."""
    from src.pitwall.agents_view.decision import build_pit_exit

    view = build_pit_exit({"action": "PIT_NOW", "pit_exit": _rejoin_payload(ahead=None)})

    sides = [row["side"] for row in view["rows"]]
    assert sides == ["behind"], f"an empty side must not render a row: {view['rows']}"
    assert view["rows"][0]["gap"] == "4.1s", "the sign is spent on the word, not shown"
