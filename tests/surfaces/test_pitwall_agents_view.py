"""AGENTS wire-to-view contract, console readouts and reasoning text."""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.surfaces.pitwall_agents_fixtures import (
    HOSTILE_TEXT,
    _host,
    _latest,
    _payload,
    plain_text,
)

REUSED_BY_PITWALL = (
    "src.pitwall.agent_formatters",
    "src.pitwall.reasoning_lines",
    "src.arcade.palette",
)


def _import_in_a_fresh_interpreter(module: str) -> set[str]:
    """Top-level packages a cold import of `module` pulls in.

    A subprocess, not `sys.modules`: by the time pytest reaches this file
    another test has already imported PySide6, so an in-process check
    would assert about the session's history rather than about the module.
    """
    script = textwrap.dedent(f"""
        import sys
        import {module}  # noqa: F401
        print(",".join(sorted({{name.split(".")[0] for name in sys.modules}})))
    """)
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    return set(result.stdout.strip().split(","))


def test_the_reused_formatters_need_no_display_stack_and_no_dataframes():
    """PITWALL's host runs in a process with no Qt, and should not pay for pandas.

    Both were true before the palette split: `agent_formatters` imported
    `dashboard.theme`, which imports PySide6 and (through
    `classify_action`) `src.arcade.strategy`, measured at 0.410 s and
    pandas. Six colour tuples and two badge builders should cost neither.

    This is also what un-skipped the palette-mirror test below: reading
    the Python palette needed libEGL on a headless runner, so the one
    guard against the two copies drifting never ran in CI.
    """
    for module in REUSED_BY_PITWALL:
        loaded = _import_in_a_fresh_interpreter(module)
        assert "PySide6" not in loaded, f"{module} drags in a display stack"
        assert "pandas" not in loaded, f"{module} drags in pandas"
        assert "pyglet" not in loaded and "arcade" not in loaded, f"{module} drags in the replay"


def test_badges_keep_literal_labels_separate_from_style():
    from src.arcade.palette import compound_pill, flag_chip

    pill = compound_pill("<b>SOFT")
    flag = flag_chip("A<B")
    assert (pill["kind"], pill["text"]) == ("pill", "<b>SOFT")
    assert (flag["kind"], flag["text"]) == ("flag", "A<B")


def _qt_token(name: str) -> str:
    """One `--qt-*` value, read out of the stylesheet that declares it.

    Not a hex written here. The ground the action is drawn on is a CSS custom
    property, and a copy of it in this file would be one more site to drift -
    which is the whole subject of `test_pitwall_tokens.py` next door.
    """

    css = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "pitwall"
        / "ui"
        / "src"
        / "styles"
        / "qt-base.css"
    ).read_text(encoding="utf-8")
    match = re.search(rf"{re.escape(name)}:\s*(#[0-9a-fA-F]{{6}})", css)
    assert match, f"{name} is not declared in qt-base.css"
    return match.group(1).lower()


def test_every_pill_and_badge_is_legible_against_its_own_fill():
    """Check actual foreground/background contrast for each label and its fallback (#965)."""
    from src.arcade.palette import (
        _COMPOUND_COLOUR_BY_LABEL,
        _FLAG_BG_BY_INTENT,
        compound_pill,
        contrast_ratio,
        flag_chip,
    )

    def rgb(value: str) -> tuple[int, int, int]:
        return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))

    subjects = [(intent, flag_chip(intent)) for intent in (*_FLAG_BG_BY_INTENT, "UNKNOWN")]
    subjects += [
        (compound, compound_pill(compound)) for compound in (*_COMPOUND_COLOUR_BY_LABEL, "UNKNOWN")
    ]
    for name, badge in subjects:
        background, foreground = badge["bg"], badge["fg"]
        ratio = contrast_ratio(rgb(background), rgb(foreground))
        assert ratio >= 4.5, f"{name}: {foreground} on {background} is {ratio:.2f}:1"

    # The action takes the same treatment, against the ground it is now drawn
    # on. The band renders it as TEXT on `--qt-panel`, so the pair that has
    # to contrast is the action colour and the card.
    #
    # **Over `_ACTION_STYLE` itself, not a hand-written list.** The old version
    # named five actions; the map holds SEVEN (DNF and ERROR are display states
    # the producer really emits) plus an unknown-key fallback that echoes the
    # raw string in ACCENT. A guard that asserts about part of an enumeration
    # is how the two missing ones would have stayed missing.
    from src.arcade.strategy import _ACTION_STYLE
    from src.pitwall.agents_view.decision import build_orchestrator

    panel = rgb(_qt_token("--qt-panel"))
    for action in (*_ACTION_STYLE, "SOMETHING_A_FUTURE_PRODUCER_SENDS"):
        built = build_orchestrator({"action": action, "confidence": 0.5})
        ratio = contrast_ratio(rgb(built["action_colour"]), panel)
        assert ratio >= 4.5, f"{action}: {built['action_colour']} on the panel is {ratio:.2f}:1"
    idle = build_orchestrator(None)
    assert contrast_ratio(rgb(idle["action_colour"]), panel) >= 4.5, "the idle action too"


def test_the_orchestrator_tab_body_is_reachable_from_the_why_module():
    """The WHY popup retains the narrative and memory of the retired reasoning tab."""
    view = _host(_payload()).get_agents_view(-1)
    tab = "".join(
        segment["text"]
        for segment in next(t for t in view["reasoning"] if t["key"] == "orchestrator")["segments"]
    )
    rendered = " ".join(
        row["text"]
        for section in view["orchestrator"]["why_detail"]["sections"]
        for row in section["rows"]
    )

    assert view["orchestrator"]["why"], "the module has a sentence on the glass"
    assert view["orchestrator"]["why"] in rendered, "and it is the opening of what the popup holds"
    for line in tab.splitlines():
        stripped = line.strip().strip("- ")
        if not stripped or stripped == "why this call changed":
            continue
        assert stripped in rendered, f"the tab showed {stripped!r} and the popup does not"


def test_every_reasoning_tab_body_is_reachable_from_its_card_tooltip():
    """Each card exposes its own reasoning and model fields from the former tab."""
    # **The fixture has to CARRY reasoning or this guard is about nothing.**
    # `_latest()` gives every agent numbers and no sentences, so the first
    # draft of this test passed against a mutation that dropped the reasoning
    # half entirely: there was none in the population it measured. The tab
    # bodies and the tooltips agreed, and both agreed with the wrong thing.
    agents = ("pace", "tire", "situation", "radio", "pit")
    latest = _latest()
    for name in agents:
        latest["per_agent"][name]["reasoning"] = (
            f"the {name} agent's own sentence for this lap, which lives nowhere else"
        )

    view = _host(_payload(latest=latest)).get_agents_view(-1)
    tabs = {
        tab["key"]: "".join(segment["text"] for segment in tab["segments"])
        for tab in view["reasoning"]
    }

    checked = 0
    for key in agents:
        tooltip = view["cards"][key]["tooltip"]
        assert tooltip is not None, f"{key} has no tooltip to reach its dump through"
        rendered = " ".join(
            f"{row['lead']} {row['text']}"
            for section in tooltip["sections"]
            for row in section["rows"]
        )
        for line in tabs[key].splitlines():
            token = line.split("=")[0].strip()
            if not token:
                continue
            checked += 1
            assert token in rendered, (
                f"{key}: the tab shows {token!r} and the tooltip does not: {rendered}"
            )

    # The enumeration itself, so an empty `per_agent` cannot make this pass by
    # having nothing to compare - and the sentences separately from the
    # numbers, because they are the half a move can drop while the count still
    # looks healthy.
    assert checked >= 25, f"only {checked} tab lines were cross-checked"
    for key in agents:
        rendered = " ".join(
            row["text"]
            for section in view["cards"][key]["tooltip"]["sections"]
            for row in section["rows"]
        )
        assert "own sentence for this lap" in rendered, f"{key}'s reasoning is not reachable"


def test_the_tyre_console_reports_what_the_wear_has_cost():
    """Show degradation in seconds per lap and keep a missing estimate distinct from zero."""

    def tyre_rows(block: dict) -> str:
        latest = _latest()
        latest["per_agent"]["tire"].update(block)
        view = _host(_payload(latest=latest)).get_agents_view(-1)
        tooltip = view["cards"]["tire"]["tooltip"]
        assert tooltip is not None, "the TIRE card has no tooltip to carry a dump"
        return " | ".join(
            f"{row['lead']}={row['text']}"
            for section in tooltip["sections"]
            for row in section["rows"]
        )

    measured = tyre_rows({"deg_cost_s": 0.412, "cumulative_deg_s": 1.284})
    assert "deg_cost_s=0.412s/lap" in measured, (
        f"the cost the scorers read is not shown: {measured}"
    )
    assert "cumulative_deg_s=1.284s/lap" in measured, f"the level is not shown: {measured}"

    absent = tyre_rows({"deg_cost_s": None, "cumulative_deg_s": None})
    for field in ("deg_cost_s", "cumulative_deg_s"):
        assert f"{field}=—s/lap" in absent, f"{field} does not render its absence: {absent}"
        assert f"{field}=0.000s/lap" not in absent, (
            f"{field} printed a fresh-tyre reading for a missing one: {absent}"
        )


def test_card_text_survives_without_html_entities():
    from src.pitwall.agent_formatters import (
        format_pace,
        format_pit,
        format_radio,
        format_rag,
        format_situation,
        format_tire,
    )

    blocks = {
        "pace": (format_pace, {"lap_time_pred": 81.0, "delta_vs_prev": -0.2}),
        "tire": (
            format_tire,
            {"compound": HOSTILE_TEXT, "warning_level": HOSTILE_TEXT, "laps_to_cliff_p50": 6.0},
        ),
        "situation": (format_situation, {"threat_level": HOSTILE_TEXT, "gap_ahead_s": 1.4}),
        "radio": (
            format_radio,
            {
                "radio_events": [{"driver": HOSTILE_TEXT, "message": HOSTILE_TEXT}],
                "rcm_events": [{"lap": 23, "message": HOSTILE_TEXT}],
                "alerts": [],
            },
        ),
        "rag": (
            format_rag,
            {
                "question": HOSTILE_TEXT,
                "answer": HOSTILE_TEXT,
                "articles": [HOSTILE_TEXT],
                "chunks": [],
            },
        ),
        "pit": (
            format_pit,
            {
                "stop_duration_p50": 22.4,
                "compound_recommendation": HOSTILE_TEXT,
                "undercut_prob": 0.6,
                "undercut_target": HOSTILE_TEXT,
            },
        ),
    }

    for name, (formatter, block) in blocks.items():
        formatted = formatter(block, active=True) if name in {"pit", "rag"} else formatter(block)
        headline, _, lines, _ = formatted
        text = " ".join(plain_text(line) for line in [headline, *(line for line, _ in lines)])
        assert "&lt;" not in text and "<span" not in text
        if name != "pace":
            assert "<img" in text.lower(), name


def test_the_tooltips_return_data_and_never_markup():
    """Keep full radio messages and a four-source RAG preview in the structured tooltip."""
    from src.pitwall.agent_formatters import radio_tooltip, rag_tooltip

    long_message = "Rear grip is going away, especially through the last sector, " + "x" * 90
    built = radio_tooltip(
        {
            "radio_events": [
                {"driver": "NOR", "message": long_message, "analysis": {"intent": "PROBLEM"}}
            ],
            "rcm_events": [{"lap": 23, "flag": "YELLOW", "message": "Debris in sector 2"}],
        }
    )
    assert built == {
        "sections": [
            {"title": "RCM", "rows": [{"lead": "L23 YELLOW", "text": "Debris in sector 2"}]},
            {"title": "Radio", "rows": [{"lead": "NOR PROBLEM", "text": long_message}]},
        ],
        "footer": None,
    }
    assert "..." not in built["sections"][1]["rows"][0]["text"], (
        "the popup carries the whole message; clamping is the renderer's job"
    )

    assert radio_tooltip(None) is None
    assert radio_tooltip({"radio_events": [], "rcm_events": []}) is None, (
        "`None` rather than an empty string: a falsy value that is also a legitimate "
        "rendering is the sentinel shape this repo keeps paying for"
    )
    assert rag_tooltip("") is None, "unstructured wire text is never a source tooltip"

    chunks = [
        {"article": f"Article {n}", "doc_type": "Sporting Regulations", "year": 2025, "text": "t"}
        for n in range(6)
    ]
    rag = rag_tooltip({"question": "how many compounds?", "chunks": chunks})
    assert rag["sections"][0] == {
        "title": "Question",
        "rows": [{"lead": "", "text": "how many compounds?"}],
    }
    assert rag["sections"][1]["title"] == "Sporting Regulations 2025 — Article 0"
    assert len(rag["sections"]) == 5, "the question plus four chunks"
    assert rag["footer"] == "+2 more"
    assert rag_tooltip({"question": "q", "chunks": []}) is None

    for value in (*built["sections"], built["footer"], *rag["sections"], rag["footer"]):
        assert "<" not in repr(value), f"markup reached the view: {value!r}"


def test_the_agents_header_takes_the_neutralisation_off_the_tick():
    """The header follows the track tick over a disagreeing agent and preserves unknown status."""
    green = _host(_payload()).get_agents_view(-1)["header"]
    assert (green["track_status"], green["track_status_colour"]) == ("GREEN", [16, 185, 129])

    under_sc = _payload()
    under_sc["arcade"]["track_status_label"] = "SAFETY CAR"
    under_sc["arcade"]["track_status_color"] = [255, 140, 0]
    sc = _host(under_sc).get_agents_view(-1)["header"]
    assert (sc["track_status"], sc["track_status_colour"]) == ("SAFETY CAR", [255, 140, 0])

    blind = _payload()
    del blind["arcade"]["track_status_label"]
    del blind["arcade"]["track_status_color"]
    unknown = _host(blind).get_agents_view(-1)["header"]
    assert unknown["track_status"] is None, "an absent status became a claim"
    assert unknown["track_status_colour"] is None

    # The pair no longer reaches the wire at all: it is filtered at the DTO
    # boundary (#1043), and that absence is guarded against the REAL producer in
    # `test_arcade_wire_contract.py`, not here - `_payload` is a hand-built dict,
    # so an absence assertion against it would only say what this file chose to
    # write.
    #
    # The injection below is therefore a key no producer sends any more, and the
    # test is deliberately kept that way: what it pins is the VIEW BUILDER, which
    # must not grow a second reader of neutralisation whatever arrives. A payload
    # whose agent says the safety car is out while the tick says green renders
    # green, because the tick is the source.
    disagreeing = _payload()
    disagreeing["strategy"]["latest"]["per_agent"]["situation"]["sc_currently_active"] = True
    still = _host(disagreeing).get_agents_view(-1)["header"]
    assert still["track_status"] == "GREEN", "the header followed the agent instead of the tick"


def test_the_radio_tooltip_carries_the_nlp_corrections():
    """Show corrections below the original radio and retain their literal free text."""
    from src.pitwall.agent_formatters import radio_tooltip

    built = radio_tooltip(
        {
            "radio_events": [
                {"driver": "NOR", "message": "Box now", "analysis": {"intent": "PROBLEM"}}
            ],
            "rcm_events": [],
            "corrections": [
                {
                    "driver": "NOR",
                    "original_intent": "PROBLEM",
                    "suggested_intent": "INFORMATION",
                    "span": "Box now",
                    "reason": "a routine call, not a complaint",
                }
            ],
        }
    )
    section = built["sections"][-1]
    assert section["title"] == "NLP corrections", (
        f"the corrections never reach the popup: {[s['title'] for s in built['sections']]}"
    )
    assert section["rows"] == [
        {
            "lead": "NOR PROBLEM reads as INFORMATION",
            "text": 'a routine call, not a complaint Quoted: "Box now"',
        }
    ]
    # It qualifies the messages above it, so a reader meets the message first.
    assert [s["title"] for s in built["sections"]] == ["Radio", "NLP corrections"]

    # A lap with a correction and no events still has something to say.
    only = radio_tooltip({"radio_events": [], "rcm_events": [], "corrections": [{"reason": "r"}]})
    assert only is not None and only["sections"][0]["title"] == "NLP corrections"

    # A hostile entry stays DATA: carried verbatim, in a str, never assembled into
    # a markup string here. That is this tooltip's whole contract - it decides what
    # is said and the TSX decides how it looks, so the string reaches a React text
    # node, which is not a parser. The thing to guard is therefore not escaping but
    # SHAPE: the moment any of this is concatenated into markup, the sink is back
    # and the escaping question returns with it (#1037).
    hostile = radio_tooltip(
        {
            "radio_events": [],
            "rcm_events": [],
            "corrections": [
                {
                    "driver": HOSTILE_TEXT,
                    "original_intent": HOSTILE_TEXT,
                    "suggested_intent": HOSTILE_TEXT,
                    "span": HOSTILE_TEXT,
                    "reason": HOSTILE_TEXT,
                }
            ],
        }
    )
    row = hostile["sections"][0]["rows"][0]
    assert set(row) == {"lead", "text"} and all(isinstance(v, str) for v in row.values())
    assert HOSTILE_TEXT in row["text"], f"the hostile string was dropped rather than carried: {row}"
    assert "&lt;" not in row["text"], (
        "escaped here, this string would render as visible entity noise in a text node"
    )


def test_the_view_is_what_the_qt_window_renders_line_for_line():
    """The golden. These strings are the Qt cards' own output, not a re-format.

    If a formatter changes, this changes with it, and that diff is the
    port staying 1:1. A TypeScript reimplementation could satisfy this
    today and drift tomorrow, which is the whole reason the view is
    computed in Python.
    """
    view = _host(_payload()).get_agents_view(-1)

    assert view["header"] == {
        "session": "Melbourne · 2025",
        "driver": "NOR",
        "lap": "L 23/57",
        "playback": "2.00× · PLAYING",
        "connection": "Connected",
        "connection_colour": "#10b981",
        "track_status": "GREEN",
        "track_status_colour": [16, 185, 129],
    }
    assert view["status_bar"] == {"text": "lap 23 · streaming", "transient": True}

    cards = view["cards"]
    assert cards["pace"]["headline"] == "Δnext -0.204s (81.00s)"
    assert [line["text"] for line in cards["pace"]["lines"]] == [
        "pred 81.00s",
        "vs median +0.12s",
        "±0.55s (CI)",
    ]
    assert cards["pace"]["status"] == "OK"

    assert cards["tire"]["headline"] == "Cliff ~6 laps · L15"
    assert cards["tire"]["status"] == "WATCH"
    assert cards["tire"]["lines"][0]["text"] == "range 4–9 laps"

    assert cards["situation"]["headline"] == "Threat MEDIUM"
    assert cards["situation"]["headline_colour"] == "#f59e0b"
    assert [line["text"] for line in cards["situation"]["lines"]] == [
        "overtake 34%",
        "safety car 8%",
        "gap 1.4s · Δpace -0.12s/lap",
    ]

    assert cards["pit"]["headline"] == "stop 22.40s → HARD"
    assert cards["radio"]["headline"] == "quiet"
    assert cards["rag"]["headline"] == "regulation loaded"


@pytest.mark.parametrize(
    "result", [None, {}, {"answer": "", "chunks": []}], ids=["null", "empty", "no-content"]
)
def test_routed_rag_without_content_is_not_rendered_as_loaded(result):
    latest = _latest()
    latest["per_agent"].update(active=["N28", "N30"], rag=result, regulation_context="")

    card = _host(_payload(latest=latest)).get_agents_view(-1)["cards"]["rag"]

    assert card["headline"] == "routed, no RAG result"
    assert card["status"] == "IDLE"
    assert card["lines"] == []
    assert card["tooltip"] is None


def test_retrieved_rag_context_without_an_answer_is_not_rendered_as_loaded():
    latest = _latest()
    latest["per_agent"].update(
        active=["N28", "N30"],
        rag={
            "question": "What happens under the Safety Car?",
            "answer": "",
            "chunks": [
                {
                    "article": "55.17",
                    "doc_type": "Sporting Regulations",
                    "year": 2025,
                    "text": "The race will end behind the safety car.",
                }
            ],
        },
        regulation_context="",
    )

    card = _host(_payload(latest=latest)).get_agents_view(-1)["cards"]["rag"]

    assert card["headline"] == "retrieved context, no RAG answer"
    assert card["status"] == "WATCH"
    assert card["tooltip"]["sections"][0]["title"] == "Question"
    assert card["tooltip"]["sections"][-1]["title"].endswith("55.17")


def test_legacy_rag_text_is_visible_but_not_mistaken_for_a_structured_answer():
    latest = _latest()
    legacy_context = "Article 55.17 applies while the Safety Car is deployed."
    latest["per_agent"].update(
        active=["N28", "N30"],
        rag=None,
        regulation_context=legacy_context,
    )

    card = _host(_payload(latest=latest)).get_agents_view(-1)["cards"]["rag"]

    assert card["headline"] == "legacy regulation context"
    assert card["status"] == "WATCH"
    assert [line["text"] for line in card["lines"]] == [legacy_context]
    assert card["tooltip"] is None


def test_structured_rag_answer_keeps_its_question_and_source_tooltip():
    latest = _latest()
    latest["per_agent"].update(
        active=["N28", "N30"],
        rag={
            "question": "What happens if the Safety Car stays out?",
            "answer": "The race ends behind the Safety Car.",
            "chunks": [
                {
                    "article": "55.17",
                    "doc_type": "Sporting Regulations",
                    "year": 2025,
                    "text": "The race will end behind the safety car.",
                }
            ],
        },
        regulation_context="must not replace the structured payload",
    )

    card = _host(_payload(latest=latest)).get_agents_view(-1)["cards"]["rag"]

    assert card["headline"] == "regulation loaded"
    assert card["status"] == "OK"
    assert card["tooltip"]["sections"][0] == {
        "title": "Question",
        "rows": [{"lead": "", "text": "What happens if the Safety Car stays out?"}],
    }
    source_title = card["tooltip"]["sections"][-1]["title"]
    assert source_title.startswith("Sporting Regulations 2025")
    assert source_title.endswith("55.17")


def test_the_situation_card_says_out_of_range_and_never_zero_per_cent():
    """`None` and `0` are opposite readings, so they prompt opposite calls.

    N27 reports None when the car ahead is beyond the overtake model's
    trained gap. Rendering that as "overtake 0%" tells the wall the model
    says NO CHANCE when it says nothing at all.
    """
    latest = _latest()
    latest["per_agent"]["situation"]["overtake_prob"] = None

    view = _host(_payload(latest=latest)).get_agents_view(-1)

    assert view["cards"]["situation"]["lines"][0]["text"] == "overtake — (out of model range)"


def test_an_active_pit_console_is_not_a_warning_unless_something_is_pressing():
    """N28 can run without an alarm. An urgent action or SC reaction gets WATCH."""
    from src.arcade.palette import TEXT_PRIMARY, WARNING, hex_str
    from src.pitwall.agent_formatters import format_pit

    block = {
        "stop_duration_p05": 21.14,
        "stop_duration_p50": 22.40,
        "stop_duration_p95": 24.81,
        "compound_recommendation": "HARD",
    }

    calm = format_pit({**block, "action": "STAY_OUT"}, active=True)
    pressing = format_pit({**block, "sc_reactive": True}, active=True)

    assert calm[0] == "stop 22.40s → HARD", "and it says STOP, not PIT"
    assert hex_str(calm[1]) == hex_str(TEXT_PRIMARY)
    assert calm[3] == "OK"
    assert hex_str(pressing[1]) == hex_str(WARNING)
    assert pressing[3] == "WATCH"
    assert pressing[0].endswith(" · SC")

    # **And the console reads its own agent's verdict, not a proxy for it.**
    # Keyed on `sc_reactive` alone, a degradation- or undercut-driven PIT_NOW
    # with low safety-car probability rendered a green OK disc while the SAME
    # card's model detail printed `action = PIT_NOW` - the glyph contradicting
    # its own dump. Asserted over the whole enumeration of
    # `PitStrategyOutput.action`, because a check on PIT_NOW alone would go on
    # passing the day a sixth value arrives.
    by_action = {
        action: format_pit({**block, "action": action}, active=True)[3]
        for action in ("PIT_NOW", "REACTIVE_SC", "UNDERCUT", "OVERCUT", "STAY_OUT")
    }
    assert by_action == {
        "PIT_NOW": "WATCH",
        "REACTIVE_SC": "WATCH",
        # A plan with a window, not a deadline. Their own amber is the UCUT line.
        "UNDERCUT": "OK",
        "OVERCUT": "OK",
        "STAY_OUT": "OK",
    }, by_action


def test_the_radio_console_ranks_severity_over_recency():
    """A flagged radio leads a newer routine message. Without an alert, newest wins."""
    from src.pitwall.agent_formatters import format_radio

    events = [
        {"driver": "NOR", "analysis": {"intent": "PROBLEM"}, "message": "no grip at the rear"},
        {"driver": "RUS", "analysis": {"intent": "INFORMATION"}, "message": "box this lap"},
    ]
    block = {
        "radio_events": events,
        "rcm_events": [],
        "alerts": [{"driver": "NOR", "intent": "PROBLEM"}],
    }

    lines = [text for text, _ in format_radio(block)[2]]
    messages = [line for line in lines if ":" in line and "radios" not in line]

    assert messages, "the console shows at least one message"
    assert "no grip at the rear" in messages[0], (
        f"the flagged radio has to lead, not the newest: {messages}"
    )
    assert any("box this lap" in line for line in messages), "and the other still fits"

    # With nothing flagged the order is recency, which is what it always was.
    quiet = {"radio_events": events, "rcm_events": [], "alerts": []}
    quiet_lines = [
        text for text, _ in format_radio(quiet)[2] if ":" in text and "radios" not in text
    ]
    assert "box this lap" in quiet_lines[0], f"unflagged falls back to newest-first: {quiet_lines}"


def test_every_console_state_has_its_own_shape():
    """Each state has a distinct glyph so its hue can be ignored."""
    from src.pitwall.agents_view.panels import STATUS_GLYPHS

    glyphs = [glyph for glyph, _ in STATUS_GLYPHS.values()]
    assert len(set(glyphs)) == len(STATUS_GLYPHS), (
        f"two console states share a glyph and differ only in colour: {STATUS_GLYPHS}"
    )
    colours = [colour for _, colour in STATUS_GLYPHS.values()]
    assert len(set(colours)) == len(STATUS_GLYPHS), f"two states share a colour: {STATUS_GLYPHS}"


def test_an_idle_console_says_what_would_wake_it_in_the_readers_language():
    """Explain missing readings and conditional routing without internal pipeline terms."""
    from src.pitwall.agent_formatters import format_pace, format_pit, format_radio, format_rag

    idle = {
        "pace": format_pace(None)[0],
        "radio": format_radio(None)[0],
        "pit": format_pit(None, active=False)[0],
        "rag": format_rag(None, active=False)[0],
    }

    assert idle["pace"] == "no reading this lap"
    assert idle["radio"] == "radio silent"
    assert idle["pit"].startswith("wakes on ")
    assert idle["rag"].startswith("wakes on ")

    # And nothing anywhere says any of it in the old dialect.
    for where, text in idle.items():
        for jargon in ("stub", "pipeline", "triggers on", "rcm"):
            assert jargon not in text.lower(), f"{where} still speaks in code: {text!r}"


def test_the_conditional_cards_read_agent_ids_and_not_block_names():
    latest = _latest()
    latest["per_agent"]["active"] = []

    cards = _host(_payload(latest=latest)).get_agents_view(-1)["cards"]

    assert cards["pit"]["status"] == "IDLE"
    assert cards["pit"]["headline"].startswith("wakes on")
    assert cards["rag"]["status"] == "IDLE"
    assert cards["rag"]["headline"].startswith("wakes on")


def test_a_tick_with_no_per_agent_block_shows_the_idle_copy_and_not_an_empty_card():
    cards = _host(_payload(latest={"lap_number": 3})).get_agents_view(-1)["cards"]

    assert cards["pace"]["headline"] == "no reading this lap"
    assert cards["radio"]["headline"] == "radio silent"
    assert all(card["status"] == "IDLE" for card in cards.values())


def test_before_the_first_connection_the_chip_says_connecting():
    """The startup chip uses the shared neutral colour before any successful connection."""
    from src.arcade.palette import TEXT_TERTIARY, WARNING, hex_str

    view = _host(_payload(), connected=False).get_agents_view(-1)

    assert view["header"]["connection"] == "Connecting..."
    assert view["header"]["connection_colour"] == hex_str(TEXT_TERTIARY)
    assert view["header"]["connection_colour"] != hex_str(WARNING), (
        "an absence must not wear the colour that means something is wrong"
    )


def test_nothing_to_render_is_none_rather_than_an_empty_view():
    assert _host(None, connected=False).get_agents_view(-1) is None


def test_status_bar_distinguishes_startup_from_unavailable_strategy():
    from src.pitwall.agents_view.panels import build_status_bar

    for message in ("Warming up strategy models…", "Loading radio corpus…"):
        assert build_status_bar({"strategy": {"error": message}})["text"] == message
    assert build_status_bar({"strategy": {"error": "internal detail"}}) == {
        "text": "Strategy unavailable",
        "transient": False,
    }


def _joined(segments) -> str:
    return "".join(segment["text"] for segment in segments)


@pytest.mark.parametrize("reasoning", ["", None, "  PIT_NOW on lap 24\nP10 is 34% and -0.42 s.  "])
@pytest.mark.parametrize(
    ("key", "metrics"),
    [
        ("orchestrator", ""),
        (
            "pace",
            "lap_time_pred   = 81.000s\n"
            "delta_vs_prev   = -0.204s\n"
            "delta_vs_median = +0.118s\n"
            "ci_p10          = 80.45s\n"
            "ci_p90          = 81.55s",
        ),
        (
            "tire",
            "compound          = MEDIUM\n"
            "current_tyre_life = 15 laps\n"
            "deg_rate          = 0.031s/lap\n"
            "deg_cost_s        = —s/lap\n"
            "cumulative_deg_s  = —s/lap\n"
            "laps_to_cliff_p10 = 4.0\n"
            "laps_to_cliff_p50 = 6.0\n"
            "laps_to_cliff_p90 = 9.0\n"
            "warning_level     = MONITOR",
        ),
        (
            "situation",
            "overtake_prob =  34.0%\n"
            "sc_prob_3lap  =   8.0%\n"
            "threat_level  = MEDIUM\n"
            "gap_ahead_s   = 1.42s\n"
            "pace_delta_s  = -0.120s",
        ),
        ("radio", "radio_events = 0\nrcm_events   = 0\nalerts       = 0"),
        (
            "pit",
            "action                  = —\n"
            "recommended_lap         = —\n"
            "compound_recommendation = HARD\n"
            "stop_duration_p05       = 21.14s\n"
            "stop_duration_p50       = 22.40s\n"
            "stop_duration_p95       = 24.81s\n"
            "undercut_prob           =  63.0%\n"
            "undercut_target         = RUS\n"
            "sc_reactive             = False",
        ),
    ],
)
def test_each_reasoning_body_is_exact_and_has_one_neutral_segment(key, metrics, reasoning):
    """All six bodies retain their text and metric newlines without token styling."""
    from src.pitwall.agents_view.reasoning import DEFAULT_COLOUR, build_reasoning

    latest = _latest()
    latest["reasoning"] = reasoning
    for block in latest["per_agent"].values():
        if isinstance(block, dict):
            block["reasoning"] = reasoning
    tabs = {tab["key"]: tab for tab in build_reasoning(latest)}

    prose = "PIT_NOW on lap 24 P10 is 34% and -0.42 s." if reasoning else ""
    if key == "orchestrator":
        expected = (prose or "— no reasoning —") + (
            "\n\n--- why this call changed ---\nlap 22: STAY_OUT (0.58)"
        )
    else:
        expected = f"{prose}\n\n{metrics}" if prose else metrics
    segments = tabs[key]["segments"]
    assert segments == [{"text": expected, "colour": DEFAULT_COLOUR, "bold": False}]


@pytest.mark.parametrize("latest", [None, {}])
def test_without_a_decision_all_six_reasoning_tabs_have_no_body(latest):
    from src.pitwall.agents_view.reasoning import build_reasoning

    tabs = build_reasoning(latest)
    assert [(tab["key"], tab["label"]) for tab in tabs] == [
        ("orchestrator", "Orchestrator"),
        ("pace", "Pace"),
        ("tire", "Tire"),
        ("situation", "Situation"),
        ("radio", "Radio"),
        ("pit", "Pit"),
    ]
    assert all(tab["segments"] == [] for tab in tabs)


@pytest.mark.parametrize("block", [None, {}])
def test_absent_agent_outputs_keep_all_six_fallback_bodies(block):
    from src.pitwall.agents_view.reasoning import DEFAULT_COLOUR, build_reasoning

    latest = {
        "reasoning": None,
        "per_agent": dict.fromkeys(("pace", "tire", "situation", "radio", "pit"), block),
    }
    tabs = build_reasoning(latest)
    assert len(tabs) == 6
    for tab in tabs:
        expected = "— no reasoning —" if tab["key"] == "orchestrator" else "— agent idle —"
        assert _joined(tab["segments"]) == expected
        assert tab["segments"] == [{"text": expected, "colour": DEFAULT_COLOUR, "bold": False}]


def test_a_tab_with_no_reasoning_still_shows_the_agents_numbers():
    """The metrics layer is the fallback, and a port that dropped it would look fine.

    `reasoning_lines.py` is not a prettier `agent_formatters`: it renders
    the same fields as a raw dump, and it is the only thing on screen when
    an agent produced no LLM reasoning at all.
    """
    from src.pitwall.agents_view.reasoning import build_reasoning

    tabs = {
        tab["key"]: _joined(tab["segments"])
        for tab in build_reasoning({"per_agent": {"pace": {"lap_time_pred": 81.0, "ci_p10": 80.4}}})
    }

    assert "lap_time_pred   = 81.000s" in tabs["pace"]
    assert "ci_p10          = 80.40s" in tabs["pace"]
    assert tabs["tire"] == "— agent idle —", "an agent with no output says so"
    assert [tab["key"] for tab in build_reasoning(None)] == [
        "orchestrator",
        "pace",
        "tire",
        "situation",
        "radio",
        "pit",
    ]


@pytest.mark.parametrize("plan_changed", [False, True], ids=["held", "changed"])
@pytest.mark.parametrize(
    ("memory", "separator"),
    [
        pytest.param(None, None, id="absent"),
        pytest.param("", None, id="empty"),
        pytest.param("lap 22: STAY_OUT (0.58)", "\n", id="lf"),
        pytest.param("lap 22: STAY_OUT (0.58)", "\r\n", id="crlf"),
        pytest.param("lap 22: STAY_OUT (0.58)", "\r", id="cr"),
    ],
)
def test_reasoning_preserves_memory_text_and_line_breaks(memory, separator, plan_changed):
    """Memory remains raw text, including whitespace and markup-like characters."""
    from src.pitwall.agents_view.reasoning import DEFAULT_COLOUR, build_reasoning

    memory_block = (
        f"{memory}{separator}  extend the lap{separator}22 target{separator}"
        f"the delta is +0.42{separator}s behind <b>PIT_NOW</b>{separator}"
        if memory
        else memory
    )
    latest = {
        "reasoning": "  UNDERCUT\nwindow opens now  ",
        "memory_block": memory_block,
        "plan_changed": plan_changed,
    }
    expected = "UNDERCUT window opens now"
    if plan_changed and memory:
        expected += "\n\n--- why this call changed ---\n" + memory_block
    segments = build_reasoning(latest)[0]["segments"]
    assert segments == [{"text": expected, "colour": DEFAULT_COLOUR, "bold": False}]


def test_the_routing_roster_is_the_routers_own_conditional_agents():
    """Compare the card routing IDs with the router without cold-importing the model stack."""
    import ast

    source = (
        Path(__file__).resolve().parents[2] / "src/agents/strategy_orchestrator.py"
    ).read_text("utf-8")
    tree = ast.parse(source)
    router = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_decide_agents_to_call"
    )
    added = {
        call.args[0].value
        for call in ast.walk(router)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "add"
        and call.args
        and isinstance(call.args[0], ast.Constant)
    }
    assert added, "the ast walk found no `activate.add(...)`; the router moved"

    from src.pitwall.agents_view.routing import ROUTING_LANES

    assert {agent_id for agent_id, _ in ROUTING_LANES} == added, (
        f"the roster and the router disagree: {ROUTING_LANES} vs {sorted(added)}"
    )


def test_no_radio_body_line_can_outgrow_the_card():
    """Bound the entire formatter line and keep room for the message after a long prefix."""
    from src.pitwall.agent_formatters import BODY_LINE_LIMIT, format_radio

    block = {
        "rcm_events": [
            {
                "lap": 23,
                "event_type": "INVESTIGATION_AFTER_THE_RACE_FOR_A_PROCEDURAL_BREACH" * 3,
                "message": "M" * 400,
            }
        ],
        "radio_events": [
            {
                "driver": "UNKNOWN_DRIVER_IDENTIFIER" * 2,
                "analysis": {"intent": "INSTRUCTION_WITH_A_VERY_LONG_CLASSIFIER_LABEL"},
                "message": "W" * 400,
            }
        ],
        "alerts": [],
    }

    lines = [text for text, _ in format_radio(block)[2]]
    transcript = [line for line in lines if ":" in line and "radios" not in line]

    assert len(transcript) == 2, f"both the RCM line and the radio line render: {lines}"
    for line in transcript:
        assert len(line) <= BODY_LINE_LIMIT, (
            f"{len(line)} visible characters against a {BODY_LINE_LIMIT} budget: {line!r}"
        )

    # And the budget is spent on the message, not eaten by the prefix: a line
    # that is all label and an ellipsis carries no transcript at all.
    for line in transcript:
        _, _, tail = line.partition(": ")
        assert len(tail.strip('"')) >= 20, f"the message keeps its floor: {line!r}"
