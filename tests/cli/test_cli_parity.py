"""Verify that the parity comparator reports the first semantic difference."""

from __future__ import annotations

from copy import deepcopy

import pytest
from cli_parity import ParityMismatch, _check_live_frames, assert_parity


def _capture() -> dict:
    return {
        "profile": "no-llm",
        "rival": None,
        "long_smoke": False,
        "argv": ["Melbourne", "NOR", "McLaren"],
        "sha256": {"pmv": "a"},
        "data_manifests": {"models": {"files": 1, "sha256": "b"}},
        "environment": {"python_hash_seed": "42"},
        "calls": [
            {
                "lap": 5,
                "decision": {"action": "STAY_OUT"},
                "row_data": {"lap_time_s": 137.108},
            }
        ],
        "race_contexts": [{"lap": 5, "gp_name": "Melbourne"}],
        "rival_panels": [],
        "header": ["Lap", "Decision"],
        "history_columns": [["Lap", "Decision"], ["Lap", "Decision"]],
        "history_widths": [[], []],
        "history_padding": [[0, 0], [0, 0]],
        "ordered_rows": [["5", "STAY_OUT"]],
        "history_chunks": ["│ 5 │ STAY_OUT │"],
        "rendered_header": ["Lap │ Decision"],
        "header_panels": [],
        "rows": [{"Lap": "5", "Lap (s)": "137.108", "Decision": "STAY_OUT"}],
        "detail": [{"lap": 5, "text": "Pace"}],
        "memory_panels": [{"lap": 5, "body": "history"}],
        "summary": {
            "Status": "All 1 lap(s) OK",
            "Actions": "STAY_OUT·1",
            "Timing": "wallclock 9.9s  avg/lap 9.9s",
        },
        "normalized_terminal": {
            "header": ["Lap", "Decision"],
            "history_columns": [["Lap", "Decision"], ["Lap", "Decision"]],
            "history_widths": [[], []],
            "history_padding": [[0, 0], [0, 0]],
            "ordered_rows": [["5", "STAY_OUT"]],
            "rendered_rows": [["5", "STAY_OUT"]],
            "rendered_header": ["Lap │ Decision"],
            "header_panels": [],
            "rows": [{"Lap": "5", "Lap (s)": "137.108", "Decision": "STAY_OUT"}],
            "detail": [["Pace"]],
            "memory": [{"lap": 5, "body": "history"}],
            "digest": {
                "Status": "All 1 lap(s) OK",
                "Actions": "STAY_OUT·1",
                "Timing": "wallclock <elapsed>  avg/lap <elapsed>",
            },
        },
        "live_frames": [
            {
                "panel_titles": ["Lap 5"],
                "panel_text": ["Lap 5 Pace"],
                "spinner_text": [],
                "line_count": 8,
                "history_table": False,
                "history_header": False,
            }
        ],
        "rich_calls": [],
        "rich_counts": {},
        "terminal_flags": {
            "is_terminal": True,
            "is_interactive": True,
            "width": 200,
            "height": 50,
        },
        "prewarm_modes": ["no-llm"],
        "rich_attempted_roles": [],
        "rich_unexpected_calls": [],
        "exit_status": 0,
        "llm_clients": 0,
        "network_attempts": 0,
    }


def test_comparator_accepts_only_elapsed_time_changes():
    pmv = _capture()
    candidate = deepcopy(pmv)
    candidate["summary"]["Timing"] = "wallclock 10.1s  avg/lap 10.1s"

    assert_parity(pmv, candidate)


def test_live_frame_check_requires_progress_and_matching_panel_content():
    detail = [{"lap": 5, "text": "Lap 5 Pace"}]
    frames = [
        {
            "panel_titles": [],
            "panel_text": [],
            "spinner_text": ["lap 5 / 5 running agents"],
            "line_count": 4,
            "history_table": False,
            "history_header": False,
        },
        {
            "panel_titles": ["Lap 5"],
            "panel_text": ["Lap 5 Pace"],
            "spinner_text": [],
            "line_count": 8,
            "history_table": False,
            "history_header": False,
        },
    ]
    _check_live_frames(frames, [5], detail, 20)

    with pytest.raises(RuntimeError, match="start and completion update"):
        _check_live_frames(frames[1:], [5], detail, 20)

    frames[1]["panel_text"] = ["Lap 5 wrong panel"]
    with pytest.raises(RuntimeError, match="content does not match"):
        _check_live_frames(frames, [5], detail, 20)


@pytest.mark.parametrize(
    ("field", "mutation", "expected_path"),
    [
        (
            "decision",
            lambda value: value["calls"][0].update(decision={"action": "PIT_NOW"}),
            "calls[0].decision.action",
        ),
        (
            "lap time",
            lambda value: value["calls"][0]["row_data"].update(lap_time_s=137.109),
            "calls[0].row_data.lap_time_s",
        ),
        (
            "missing row",
            lambda value: value["rows"].clear(),
            "rows.length",
        ),
        (
            "error row with exit zero",
            lambda value: value["rows"][0].update(Decision="[ERROR]"),
            "rows[0].Decision",
        ),
        (
            "memory panel",
            lambda value: value["normalized_terminal"].update(memory=[]),
            "normalized_terminal.memory.length",
        ),
        (
            "fake summary counter",
            lambda value: value["normalized_terminal"]["digest"].update(Actions="STAY_OUT·2"),
            "normalized_terminal.digest.Actions",
        ),
        (
            "missing Live frame",
            lambda value: value["live_frames"].clear(),
            "live_frames.length",
        ),
    ],
)
def test_comparator_rejects_changed_decisions_rows_and_panels(field, mutation, expected_path):
    pmv = _capture()
    candidate = deepcopy(pmv)
    mutation(candidate)

    with pytest.raises(ParityMismatch) as error:
        assert_parity(pmv, candidate)
    assert expected_path in str(error.value)
