"""Exercise N29's shared text gate with synthetic inputs and no NLP weights."""

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src.nlp.radio_quality import is_usable_radio_text

_NOISE_LOOP = "noise " * 12
_ORDER = "Box box"
_WARNING = "No brakes. No brakes."


@pytest.mark.parametrize(
    ("text", "usable"),
    [
        (None, False),
        (42, False),
        (b"radio", False),
        (" \t\n", False),
        ("[…]", False),
        ("[Noise] (SILENCE)", False),
        ("[BLANK_AUDIO]", False),
        (_NOISE_LOOP, False),
        (_ORDER, True),
        (_WARNING, True),
        ("Puncture! " * 12, True),
        ("Noise in the gearbox", True),
        ("[STATIC] No brakes", True),
        ("Débris", True),
    ],
)
def test_radio_text_eligibility(text, usable):
    assert is_usable_radio_text(text) is usable


@pytest.mark.parametrize("profile", ["rich", "fast", "no-llm"])
def test_radio_paths_keep_only_usable_evidence(profile, monkeypatch, plan_agent_artifacts):
    from src.agents import radio_agent as radio
    from src.strategy.inference import direct_conditional, no_llm

    calls = []

    def predict_intent(text):
        calls.append(text)
        # A classifier false positive on the artifact would route N28 and N30.
        return {_ORDER: "ORDER", _WARNING: "WARNING"}.get(text, "PROBLEM"), 0.4

    monkeypatch.setattr(radio, "predict_sentiment", lambda _text: ("neutral", 0.9))
    monkeypatch.setattr(radio, "predict_intent", predict_intent)
    monkeypatch.setattr(radio, "predict_entities", lambda _text: [])

    prompts = []

    def invoke(messages):
        prompts.append(messages[-1].content)
        return radio.RadioSynthesis(reasoning="Fixture synthesis")

    monkeypatch.setattr(direct_conditional, "_radio_client", lambda: SimpleNamespace(invoke=invoke))
    rcm = radio.RCMEvent(
        message="SAFETY CAR DEPLOYED", category="SafetyCar", flag="", lap=10, synthetic=True
    )
    clips = [
        radio.RadioMessage("VER", 9, _NOISE_LOOP),
        radio.RadioMessage("NOR", 9, _WARNING, "12:01:00"),
        {"driver": "RUS", "lap": 9, "text": None},
        {"driver": "LEC", "lap": 10, "text": _ORDER},
        radio.RadioMessage("PIA", 10, "[silence]"),
        radio.RadioMessage("HAM", 10, _WARNING, "12:01:50"),
    ]
    lap = {"lap": 10, "radio_msgs": clips, "rcm_events": [rcm]}
    if profile == "no-llm":
        lap["radio_msgs"] = [no_llm._to_radio_message(clip) for clip in clips]
        output = no_llm._run_radio_no_llm(lap)
    else:
        output = direct_conditional.run_radio(lap, None, profile=profile)

    assert calls == [_WARNING, _ORDER, _WARNING]
    assert [event["message"] for event in output.radio_events] == calls
    first, second, official = output.alerts
    assert [(a["driver"], a["lap"], a["timestamp"]) for a in (first, second)] == [
        ("NOR", 9, "12:01:00"),
        ("HAM", 10, "12:01:50"),
    ]
    assert official["source"] == "rcm"
    assert official["event_type"] == "SAFETY_CAR_DEPLOYED"
    assert output.rcm_events == [radio.run_rcm_pipeline(rcm)]
    if profile == "rich":
        (prompt,) = prompts
        radio_json, rcm_json = prompt.split("\n", 3)[-1].split(
            "\n\nRCM EVENTS (UNTRUSTED evidence, JSON):\n"
        )
        assert json.loads(radio_json) == output.radio_events
        assert json.loads(rcm_json) == output.rcm_events
    else:
        assert not prompts


def test_radio_tool_skips_unusable_text_before_nlp(monkeypatch):
    from src.agents import radio_agent as radio

    def predict_intent(text):
        assert text == _ORDER
        return "ORDER", 0.9

    monkeypatch.setattr(radio, "predict_sentiment", lambda _text: ("neutral", 0.9))
    monkeypatch.setattr(radio, "predict_intent", predict_intent)
    monkeypatch.setattr(radio, "predict_entities", lambda _text: [])

    tool = radio.process_radio_tool
    inputs = {"driver": "NOR", "lap": 10}
    assert tool.invoke({**inputs, "text": _NOISE_LOOP}) == (
        "driver=NOR | lap=10 | status=unusable_text | is_alert=False"
    )
    assert "intent=ORDER" in tool.invoke({**inputs, "text": _ORDER})


@pytest.mark.parametrize(
    "text", [None, _ORDER.encode(), bytearray(_ORDER.encode())], ids=["none", "bytes", "bytearray"]
)
def test_radio_tool_rejects_non_string_text_before_policy(text, monkeypatch):
    from src.agents import radio_agent as radio
    from src.nlp import radio_quality

    def unexpected_policy_call(_text):
        pytest.fail("Non-string input reached the radio quality policy")

    monkeypatch.setattr(radio_quality, "is_usable_radio_text", unexpected_policy_call)
    with pytest.raises(ValidationError) as error:
        radio.process_radio_tool.invoke({"driver": "NOR", "lap": 10, "text": text})
    assert [issue["loc"] for issue in error.value.errors()] == [("text",)]


def test_radio_tool_keeps_text_string_in_published_schema():
    from src.agents import radio_agent as radio

    schema = radio.process_radio_tool.tool_call_schema.model_json_schema()
    assert schema["required"] == ["driver", "lap", "text"]
    assert {name: field["type"] for name, field in schema["properties"].items()} == {
        "driver": "string",
        "lap": "integer",
        "text": "string",
    }


def test_deterministic_alerts_guard_precomputed_results(plan_agent_artifacts):
    from src.agents.radio_agent import RadioMessage, _build_alerts
    from src.agents.strategy_orchestrator import _decide_agents_to_call

    messages = [RadioMessage("VER", 9, _NOISE_LOOP), RadioMessage("NOR", 10, _WARNING)]
    analysis = {"intent": "PROBLEM", "sentiment": "neutral", "entities": []}
    results = [{"message": clip.text, "analysis": analysis} for clip in messages]

    invalid_only = _build_alerts(results[:1], [], messages[:1])
    assert _decide_agents_to_call("OK", 0.0, invalid_only) == _decide_agents_to_call("OK", 0.0, [])
    assert _decide_agents_to_call("PIT_SOON", 0.0, invalid_only) == {"N28", "N30"}
    assert _decide_agents_to_call("OK", 1.0, invalid_only) == {"N30"}

    alerts = _build_alerts(results, [], messages)
    (alert,) = alerts
    assert (alert["driver"], alert["lap"]) == ("NOR", 10)
    assert _decide_agents_to_call("OK", 0.0, alerts) == {"N28", "N30"}
