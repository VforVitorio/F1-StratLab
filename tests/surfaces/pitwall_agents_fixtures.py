"""Representative strategy ticks and a real host for the AGENTS view tests."""

from __future__ import annotations

from tests.surfaces.fake_stream_client import FakeStreamClient

HOSTILE_TEXT = '<img src=x onerror="boom">'


def plain_text(line):
    """Flatten the visible text of a readout with typed badge fragments."""
    if isinstance(line, str):
        return line
    return "".join(part if isinstance(part, str) else part["text"] for part in line)


def _latest(lap: int = 23) -> dict:
    """A LapDecision block with the field names the agents really emit."""
    return {
        "lap_number": lap,
        "compound": "MEDIUM",
        "tyre_life": lap - 8,
        "lap_time_s": 81.234,
        "action": "PIT_NOW",
        "confidence": 0.71,
        "reasoning": "the undercut window against RUS opens now",
        "scenario_scores": {"PIT_NOW": 0.71, "STAY_OUT": 0.29},
        "pace_mode": "PUSH",
        "risk_posture": "AGGRESSIVE",
        "pit_lap_target": lap + 1,
        "compound_next": "HARD",
        "undercut_target": "RUS",
        "memory_block": f"lap {lap - 1}: STAY_OUT (0.58)",
        "plan_changed": True,
        # **Two branches and two risks, without which every contingency assertion
        # below is about the empty set.** The first carries a `switch_to` whose
        # wire form differs from its label, which is what makes the label
        # assertion able to fail.
        "contingencies": [
            {
                "trigger": "if RUS pits within two laps",
                "switch_to": "PIT_NOW",
                "priority": "HIGH",
                "rationale": "the undercut window shuts once he clears traffic",
            },
            {
                "trigger": "if the safety car is deployed before L28",
                "switch_to": "STAY_OUT",
                "priority": "MEDIUM",
                "rationale": "track position beats the tyre delta under neutralisation",
            },
        ],
        "key_risks": ["rejoin into traffic", "the cliff arrives before the stop"],
        "per_agent": {
            "pace": {
                "lap_time_pred": 81.0,
                "delta_vs_prev": -0.204,
                "delta_vs_median": 0.118,
                "ci_p10": 80.45,
                "ci_p90": 81.55,
            },
            "tire": {
                "compound": "MEDIUM",
                "current_tyre_life": lap - 8,
                "deg_rate": 0.031,
                "laps_to_cliff_p10": 4.0,
                "laps_to_cliff_p50": 6.0,
                "laps_to_cliff_p90": 9.0,
                "warning_level": "MONITOR",
            },
            "situation": {
                "overtake_prob": 0.34,
                "sc_prob_3lap": 0.08,
                "threat_level": "MEDIUM",
                "gap_ahead_s": 1.42,
                "pace_delta_s": -0.12,
            },
            "radio": {"radio_events": [], "rcm_events": [], "alerts": []},
            "pit": {
                "stop_duration_p05": 21.14,
                "stop_duration_p50": 22.40,
                "stop_duration_p95": 24.81,
                "compound_recommendation": "HARD",
                "undercut_prob": 0.63,
                "undercut_target": "RUS",
                "sc_reactive": False,
            },
            "rag": {
                "question": "q",
                "answer": "Two dry specifications are still required.",
                "articles": ["Article 30.5(m)"],
                "chunks": [],
            },
            "active": ["N28", "N30"],
        },
    }


def _payload(
    seq: int = 7, lap: int = 23, latest: dict | None = None, tail: list | None = None
) -> dict:
    return {
        "schema_version": 2,
        "seq": seq,
        "arcade": {
            "gp_name": "Melbourne",
            "year": 2025,
            "lap": lap,
            "total_laps": 57,
            "driver_main": "NOR",
            # The decoded pair the producer publishes so no consumer reads the
            # digits. Present here rather than omitted, because a fixture without
            # them exercises only the unknown branch of everything downstream.
            "track_status_label": "GREEN",
            "track_status_color": [16, 185, 129],
        },
        "playback": {"speed": 2.0, "paused": False, "frame_index": 1000, "total_frames": 9000},
        "strategy": {
            "start": {"gp": "Melbourne", "year": 2025, "driver": "NOR"},
            "latest": _latest(lap) if latest is None else latest,
            "history_tail": tail or [],
            "error": None,
        },
    }


def _host(payload=None, connected=True):
    from src.pitwall.host import PitwallHost

    return PitwallHost(FakeStreamClient(payload, connected), window_count=1)
