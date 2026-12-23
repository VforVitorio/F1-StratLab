"""Exercise the local PMV harness without requiring model weights."""

import io
import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from pmv_baseline import (
    PIT_CONFIG,
    PMV_SCRIPT,
    BaselineConsole,
    capture,
    check_baseline,
    effective_melbourne_traversal,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from scripts.cli import runner
from scripts.cli.run_result import RunResult

HERE = Path(__file__).resolve().parent


def test_offline_guard_rejects_a_caught_connection():
    code = """
import socket
from pmv_baseline import install_network_guard, require_offline

attempts = install_network_guard()
with socket.socket() as connection:
    try:
        connection.connect(("192.0.2.1", 443))
    except ConnectionError as error:
        print(error)
    else:
        raise AssertionError("The connection was not blocked")
require_offline(attempts, [])
"""
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-c", code],
        cwd=HERE,
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )
    assert result.returncode == 1
    assert "Offline baseline blocked socket.connect" in result.stdout
    assert "Blocked network attempts=['socket.connect']" in result.stderr


@pytest.mark.parametrize("missing_asset", ["pit_config", "featured"])
def test_baseline_reports_missing_assets(tmp_path, missing_asset):
    source = tmp_path / "source"
    pmv = source / PMV_SCRIPT
    pmv.parent.mkdir(parents=True)
    pmv.write_text("raise AssertionError('Preflight must run before PMV import')", encoding="utf-8")
    data = tmp_path / "data"
    featured = data / "processed/laps_featured_2025.parquet"
    config = data / PIT_CONFIG
    if missing_asset == "featured":
        config.parent.mkdir(parents=True)
        config.write_text("{}", encoding="utf-8")
    expected_missing = config if missing_asset == "pit_config" else featured
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            str(HERE / "pmv_baseline.py"),
            "--source-root",
            str(source),
            "--data-root",
            str(data),
            "--raw-dir",
            str(data),
            "--featured",
            str(featured),
        ],
        capture_output=True,
        encoding="utf-8",
        timeout=10,
    )
    assert result.returncode == 1
    assert f"Missing local baseline asset: {expected_missing}" in result.stderr
    assert not result.stdout


def test_baseline_rejects_external_config_for_legacy_projection(tmp_path, monkeypatch):
    from src.agents import position_projection

    source = tmp_path / "source"
    monkeypatch.setattr(
        position_projection, "__file__", str(source / "src/agents/position_projection.py")
    )
    monkeypatch.delattr(position_projection, "_read_traversal_table")
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "assets"))
    with pytest.raises(RuntimeError, match="Legacy projection"):
        effective_melbourne_traversal(source, fallback_seconds=20.0)


@pytest.mark.parametrize("seconds", [15.740450000000003, 20.0, None])
def test_effective_melbourne_traversal_reads_configured_root(tmp_path, monkeypatch, seconds):
    from src.agents import position_projection

    projection_source = tmp_path / "src/agents/position_projection.py"
    monkeypatch.setattr(position_projection, "__file__", str(projection_source))
    data = tmp_path / "assets"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data))
    config = data / PIT_CONFIG
    config.parent.mkdir(parents=True)
    lookup = {} if seconds is None else {"Australian Grand Prix": seconds}
    config.write_text(json.dumps({"circuit_traversal_lookup": lookup}), encoding="utf-8")

    if seconds in (None, 20.0):
        with pytest.raises(
            RuntimeError, match="Melbourne requires a circuit-specific pit traversal"
        ):
            effective_melbourne_traversal(tmp_path, fallback_seconds=20.0)
    else:
        assert effective_melbourne_traversal(tmp_path, fallback_seconds=20.0) == {
            "config": str(config),
            "seconds": seconds,
        }


def test_capture_rejects_an_unpinned_pmv_before_loading_it(tmp_path):
    pmv = tmp_path / PMV_SCRIPT
    pmv.parent.mkdir()
    pmv.write_text("raise AssertionError('Modified PMV must not run')", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Unexpected protected PMV SHA-256"):
        capture(Namespace(source_root=tmp_path), [], [])


def _baseline_case(rival=None):
    laps = [5, 6, 7]
    headers = ["Lap", "Lap (s)", "Decision", "Reasoning"]
    rows = [
        {"Lap": str(lap), "Lap (s)": "137.108", "Decision": "STAY_OUT", "Reasoning": "Hold"}
        for lap in laps
    ]
    rival_line = ""
    if rival:
        headers.insert(2, "Rival")
        for row in rows:
            row["Rival"] = "P2 MED/7 +0.4s"
        rival_line = "\nRival  P2 MED/7 +0.4s"
    data = {
        "calls": [
            {
                "lap": lap,
                "decision": {"action": "STAY_OUT"},
                "row_data": {
                    "lap_time_s": 137.108,
                    "position": 1,
                    "compound": "MEDIUM",
                    "tyre_life": 7,
                },
                "outputs": {
                    "pit_out": None,
                    "regulation_context": "",
                    "radio_out": {"alerts": []},
                },
            }
            for lap in laps
        ],
        "headers": [headers],
        "rows": rows,
        "detail": [
            {"lap": lap, "title": f"Lap {lap}", "text": f"Pace recommendation{rival_line}"}
            for lap in laps
        ],
        "summary": {
            "Status": "All 3 lap(s) OK",
            "Positions": "P1 → P1  ±0",
            "Actions": "STAY_OUT·3",
            "Agents": "pit 0  rag 0  radio alerts 0  radio src synthetic",
            "Stint": "final MEDIUM/7  compound switches 0",
            "Timing": "wallclock 9.9s  avg/lap 3.3s  best lap 137.108s  worst lap 137.108s",
        },
        "memory_panels": [],
        "rival": rival,
        "race_contexts": [
            {"lap": lap, "gp_name": "Melbourne", "traversal_s": 15.74045} for lap in laps
        ],
        "rival_panels": [
            {
                "lap": lap,
                "data": (
                    {
                        "driver": rival,
                        "position": 2,
                        "compound": "MEDIUM",
                        "tyre_life": 7,
                        "interval_to_driver_s": 0.4,
                    }
                    if rival
                    else None
                ),
            }
            for lap in laps
        ],
        "expected_traversal": 15.74045,
    }
    data["history_columns"] = [headers.copy(), *[headers.copy() for _ in rows]]
    data["history_widths"] = [[] for _ in data["history_columns"]]
    data["history_padding"] = [(0, 0) for _ in data["history_columns"]]
    data["history_chunks"] = [
        f"│ {' │ '.join(row.get(column, '') for column in headers)} │" for row in rows
    ]
    data["rendered_header"] = f"│ {' │ '.join(headers)} │"
    data["rendered_digest"] = "Run complete\n" + "\n".join(
        f"│ {field}  {value} │" for field, value in data["summary"].items()
    )
    data["rendered_output"] = (
        data["rendered_header"]
        + "\n"
        + "\n".join([*data["history_chunks"], data["rendered_digest"]])
    )
    return data


def _refresh_rendered_row(baseline, index):
    headers = baseline["headers"][0]
    cells = [baseline["rows"][index].get(header, "") for header in headers]
    baseline["history_chunks"][index] = f"│ {' │ '.join(cells)} │"


def _refresh_rendered_summary(baseline):
    fields = [f"│ {name}  {value} │" for name, value in baseline["summary"].items()]
    baseline["rendered_digest"] = "Run complete\n" + "\n".join(fields)


def test_baseline_requires_actions_data_and_per_lap_traversal():
    check_baseline(**_baseline_case())

    missing_decision = _baseline_case()
    missing_decision["calls"][1]["decision"] = {"action": None}
    with pytest.raises(RuntimeError, match="concrete strategy action"):
        check_baseline(**missing_decision)

    empty_row = _baseline_case()
    empty_row["rows"][1] = {"Lap": "6"}
    with pytest.raises(RuntimeError, match="Lap 6 decision cell"):
        check_baseline(**empty_row)

    fallback = _baseline_case()
    fallback["race_contexts"][1]["traversal_s"] = 20.0
    with pytest.raises(RuntimeError, match="used the wrong pit traversal"):
        check_baseline(**fallback)


def test_h2h_baseline_requires_visible_matching_rival():
    check_baseline(**_baseline_case(rival="VER"))

    missing_rival = _baseline_case(rival="VER")
    missing_rival["rival_panels"][1]["data"] = None
    with pytest.raises(RuntimeError, match="no matching rival data"):
        check_baseline(**missing_rival)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("Decision", "PIT_NOW·PUSH·AGR", "Lap 6 decision cell"),
        ("Decision", "[ERROR]", "Lap 6 decision cell"),
        ("Lap (s)", "1137.108", "Lap 6 time cell"),
        ("Lap (s)", "137.1089", "Lap 6 time cell"),
    ],
)
def test_history_rejects_incorrect_cells_even_if_reasoning_contains_expected_values(
    field, value, message
):
    baseline = _baseline_case()
    baseline["rows"][1]["Reasoning"] = "STAY_OUT at 137.108, even on alternative scenarios."
    baseline["rows"][1]["Decision"] = "STAY_OUT·NEUT·BAL"
    _refresh_rendered_row(baseline, 1)
    check_baseline(**baseline)
    baseline["rows"][1][field] = value
    with pytest.raises(RuntimeError, match=message):
        check_baseline(**baseline)


def test_history_rejects_missing_row():
    baseline = _baseline_case()
    del baseline["rows"][1]
    with pytest.raises(RuntimeError, match="Expected history rows"):
        check_baseline(**baseline)


def test_history_rejects_swapped_visible_time_and_decision_cells():
    baseline = _baseline_case()
    baseline["history_chunks"][1] = "│ 6 │ STAY_OUT │ 137.108 │ Hold │"

    with pytest.raises(RuntimeError, match="visible cells have wrong order"):
        check_baseline(**baseline)


def test_summary_requires_all_fields_in_emitted_digest_and_rejects_diagnostics():
    baseline = _baseline_case()
    baseline["rendered_digest"] = "Run complete\nStatus All 3 lap(s) OK\nActions STAY_OUT·3"
    with pytest.raises(RuntimeError, match="emitted summary rows differ"):
        check_baseline(**baseline)

    baseline = _baseline_case()
    baseline["rendered_output"] += "\n[ERROR] unexpected diagnostic"
    with pytest.raises(RuntimeError, match="emitted an error diagnostic"):
        check_baseline(**baseline)

    baseline = _baseline_case()
    baseline["rendered_output"] += "\nRuntimeError: unexpected candidate diagnostic"
    with pytest.raises(RuntimeError, match="emitted an error diagnostic"):
        check_baseline(**baseline)


def test_summary_rejects_values_in_the_wrong_visible_rows():
    baseline = _baseline_case()
    visible_rows = [f"│ {name}  {value} │" for name, value in baseline["summary"].items()]
    visible_rows[0] = f"│ Status  {baseline['summary']['Actions']} │"
    visible_rows[2] = f"│ Actions  {baseline['summary']['Status']} │"
    baseline["rendered_digest"] = "Run complete\n" + "\n".join(visible_rows)

    with pytest.raises(RuntimeError, match="emitted summary rows differ"):
        check_baseline(**baseline)


@pytest.mark.parametrize("surface", ["history", "detail"])
def test_h2h_rejects_p20_when_expected_rival_position_is_p2(surface):
    baseline = _baseline_case(rival="VER")
    if surface == "history":
        baseline["rows"][1]["Rival"] = "P20 MED/7 +0.4s"
        baseline["rows"][1]["Reasoning"] = "The rival used to be P2."
        _refresh_rendered_row(baseline, 1)
        message = "Lap 6 rival cell"
    else:
        baseline["detail"][1]["text"] = "Pace P2\nRival  P20 MED/7 +0.4s"
        message = "Lap 6 detail panel"
    with pytest.raises(RuntimeError, match=message):
        check_baseline(**baseline)


@pytest.mark.parametrize(
    "actions",
    ["STAY_OUT·30", "STAY_OUT·3 PIT_NOW·1", "STAY_OUT·2 STAY_OUT·1", "STAY_OUT·3 extra"],
)
def test_summary_rejects_wrong_extra_duplicate_and_malformed_action_counts(actions):
    baseline = _baseline_case()
    baseline["summary"]["Actions"] = actions
    with pytest.raises(RuntimeError, match="action count"):
        check_baseline(**baseline)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("Positions", "P20 → P1  +19", "Summary positions"),
        ("Agents", "pit 1  rag 0  radio alerts 0  radio src synthetic", "Summary agent counts"),
        ("Stint", "final HARD/7  compound switches 0", "Summary stint"),
        (
            "Timing",
            "wallclock 9.9s  avg/lap 3.3s  best lap 137.109s  worst lap 137.108s",
            "Summary race lap times",
        ),
    ],
)
def test_summary_recomputes_positions_agents_stint_and_race_times(field, value, message):
    baseline = _baseline_case()
    baseline["summary"][field] = value
    with pytest.raises(RuntimeError, match=message):
        check_baseline(**baseline)


def _print_summary(console, timing):
    summary = Table.grid(padding=(0, 2))
    for label, value in (
        ("Status", "All 3 lap(s) OK"),
        ("Positions", "P1 → P1"),
        ("Actions", "[green]STAY_OUT[/green]·3"),
        ("Agents", "pit 0"),
        ("Stint", "final MEDIUM/7"),
        ("Timing", timing),
    ):
        summary.add_row(label, value)
    console.print(Panel(summary, title="Run complete", expand=False))


def test_structured_capture_preserves_wrapped_reasoning_and_complete_panels():
    console = BaselineConsole(width=55, height=2)
    columns = ("Lap", "Lap (s)", "Decision", "Reasoning")
    console.print(Table(*columns))
    row = Table(*columns, show_header=False)
    reasoning = "First line of strategy evidence. " * 4 + "Wrapped reasoning tail."
    row.add_row("6", "137.108", Text("PIT_NOW"), Text(reasoning))
    console.print(row)
    assert len(console.file.getvalue().splitlines()) > 4
    assert console.rows[0]["Reasoning"] == reasoning

    memory = "Prior call: STAY_OUT\nPit plan from lap 5\nMemory tail after the fold."
    console.print(Panel(Text(memory), title="why this call changed"))
    console.record_detail(
        6, Panel(Text("Pace evidence\nPlan details\nDetail tail after the fold."), title="Lap 6")
    )
    assert console.memory_panels[0]["lap"] == 6
    assert console.memory_panels[0]["body"] == memory
    assert "Memory tail after the fold." in console.memory_panels[0]["text"]
    assert "Detail tail after the fold." in console.detail[0]["text"]

    _print_summary(console, "wallclock 9.9s  avg/lap 3.3s")
    snapshot = console.normalized()
    assert snapshot["rows"][0]["Reasoning"].endswith("Wrapped reasoning tail.")
    assert any("Detail tail after the fold." in line for line in snapshot["detail"][0])
    assert any("Memory tail after the fold." in line for line in snapshot["memory"][0]["text"])

    baseline = _baseline_case()
    baseline["calls"][1].update(decision={"action": "PIT_NOW"}, history=memory)
    baseline["rows"][1]["Decision"] = "PIT_NOW"
    _refresh_rendered_row(baseline, 1)
    baseline["summary"]["Actions"] = "STAY_OUT·2 PIT_NOW·1"
    _refresh_rendered_summary(baseline)
    baseline["memory_panels"] = console.memory_panels
    check_baseline(**baseline)
    baseline["memory_panels"][0]["body"] = memory.splitlines()[0]
    with pytest.raises(RuntimeError, match="Changed-call memory"):
        check_baseline(**baseline)
    baseline["memory_panels"] = []
    with pytest.raises(RuntimeError, match="Changed-call memory"):
        check_baseline(**baseline)


def test_summary_normalization_ignores_timing_width_and_keeps_race_times():
    def snapshot(elapsed, best, worst):
        console = BaselineConsole(width=74)
        console.print(Table("Lap", "Lap (s)", "Decision"))
        _print_summary(console, f"{elapsed}  best lap {best}s  worst lap {worst}s")
        return console.digest, console.normalized()["digest"]

    early, early_normalized = snapshot("wallclock 9.9s  avg/lap 3.3s", "137.108", "139.212")
    late, late_normalized = snapshot("wallclock 30.3s  avg/lap 10.1s", "137.108", "139.212")
    assert early != late
    assert early_normalized == late_normalized
    assert late_normalized["Timing"] == (
        "wallclock <elapsed>  avg/lap <elapsed>  best lap 137.108s  worst lap 139.212s"
    )
    _, changed_best = snapshot("wallclock 30.3s  avg/lap 10.1s", "137.109", "139.212")
    _, changed_worst = snapshot("wallclock 30.3s  avg/lap 10.1s", "137.108", "139.213")
    assert changed_best != late_normalized
    assert changed_worst != late_normalized


@pytest.mark.parametrize("rival", [None, "VER"], ids=["single", "h2h"])
def test_wizard_dispatches_validated_run_to_worker(monkeypatch, rival):
    root = HERE.parents[1]
    monkeypatch.setattr(runner, "console", Console(file=io.StringIO(), force_terminal=False))
    raw_dir = root / "data" / "raw" / "2025"
    monkeypatch.setattr(runner, "_pick_prepared_race", lambda _: raw_dir / "Melbourne")
    monkeypatch.setattr(runner, "pick_driver", lambda *_, **_kw: ("NOR", "McLaren"))
    monkeypatch.setattr(
        runner, "_load_driver_data", lambda *_, **_kw: {"NOR": ("McLaren", [5, 6, 7])}
    )
    monkeypatch.setattr(runner, "pick_laps", lambda *_: "5-7")
    monkeypatch.setattr(runner, "pick_provider", lambda _dotenv_path: "no-llm")
    monkeypatch.setattr(runner, "pick_rival_code", lambda *_, **_kw: rival)
    validated = Namespace(no_llm=True, provider=None, gp_name="Melbourne", driver="NOR")
    parsed = []

    def parse(argv, *, prog):
        parsed.append((argv, prog))
        return validated

    monkeypatch.setattr("scripts.f1_sim.parse_and_validate", parse)

    class CaptureWorker:
        calls = []

        def run(self, args, fallback_cmd, *, request_id, t0_ns):
            self.calls.append((args, fallback_cmd, request_id, t0_ns))
            return RunResult(
                request_id=request_id,
                process_status=0,
                provider=None,
                lap_status_counts={"OK": 3, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0},
                prewarm_succeeded=True,
                worker_healthy=True,
                t0_ns=t0_ns,
                t1_ns=t0_ns + 1,
                t2_ns=t0_ns + 2,
                worker_pid=1234,
                used_fallback=False,
            )

    worker = CaptureWorker()
    monkeypatch.setattr(
        runner,
        "run_subprocess",
        lambda *_args: pytest.fail("a valid run should stay in the worker"),
    )
    launch = runner.run_h2h if rival else runner.run_single
    launch(["Melbourne"], root, root / "scripts", worker)
    expected = [
        sys.executable,
        str(root / "scripts/f1_sim.py"),
        "Melbourne",
        "NOR",
        "McLaren",
        "--year",
        "2025",
        "--no-llm",
        "--laps",
        "5-7",
    ]
    if rival:
        expected.extend(["--rival", rival])
    expected.extend(["--raw-dir", str(raw_dir), "--no-first-run"])
    assert parsed == [(expected[2:], "f1-strat")]
    assert len(worker.calls) == 1
    args, fallback_cmd, request_id, t0_ns = worker.calls[0]
    assert args is validated
    assert fallback_cmd == expected
    assert request_id and t0_ns > 0
