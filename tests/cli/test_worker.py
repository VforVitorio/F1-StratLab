"""Exercise the worker supervisor over real spawn processes and pipes."""

from __future__ import annotations

import _thread
import json
import multiprocessing
import os
import pickle
import struct
import subprocess
import sys
import time
from argparse import Namespace
from dataclasses import replace
from pathlib import Path
from threading import Thread
from types import ModuleType

import pytest

from scripts.cli import worker
from scripts.cli.run_result import RunResult

ROOT = Path(__file__).resolve().parents[2]
OFFLINE_GUARD_DIR = Path(__file__).parent / "offline_probe"


def _provider(args):
    return None if args.no_llm else args.provider


def _result(args, *, request_id, t0_ns, on_progress):
    if request_id == "fail":
        raise RuntimeError("local simulation failure")
    if request_id == "interrupt":
        raise KeyboardInterrupt
    on_progress()
    return RunResult(
        request_id=request_id,
        process_status=0,
        provider=_provider(args),
        lap_status_counts={"OK": 1, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0},
        prewarm_succeeded=True,
        worker_healthy=request_id != "unhealthy",
        t0_ns=t0_ns,
        t1_ns=t0_ns + 1,
        t2_ns=t0_ns + 2,
        worker_pid=os.getpid(),
        used_fallback=False,
    )


def _install_fake_simulation():
    simulation = ModuleType("scripts.cli.simulate")
    simulation.run_simulation_result = _result
    sys.modules[simulation.__name__] = simulation


# Keep the real target in this module so the wrapper can call it in a fresh interpreter.
_real_worker_main = worker._worker_main


def _simulation_child(connection, provider, plan_selection):
    _install_fake_simulation()
    _real_worker_main(connection, provider, plan_selection)


def _protocol_child(connection, provider, plan_selection):
    mode = os.environ["STRATLAB_WORKER_TEST_MODE"]
    trace = Path(os.environ["STRATLAB_WORKER_TEST_TRACE"])
    with connection:
        _record(trace, f"pid={os.getpid()}")
        if mode in {"no-ready", "bad-ready"}:
            if mode == "bad-ready":
                connection.send(("UNEXPECTED", None, None))
            assert connection.recv() == ("STOP", None, None)
            _record(trace, "stop")
            return

        connection.send(("READY", None, None))
        if mode == "not-reading":
            time.sleep(30)
            return

        kind, request_id, payload = connection.recv()
        assert kind == "RUN"
        _record(trace, f"run={request_id}")
        if mode == "dead":
            os._exit(7)
        if mode == "silent-before-accepted":
            time.sleep(30)
            return

        connection.send(("ACCEPTED", request_id, None))
        if mode == "silent-after-accepted":
            time.sleep(30)
            return
        if mode == "partial-frame":
            frame = pickle.dumps(("PROGRESS", request_id, None))
            if sys.platform == "win32":
                # Named pipes preserve message boundaries. Send a truncated pickle.
                connection.send_bytes(frame[:-2])
            else:
                # A stream pipe can advertise a full frame and stop mid-payload.
                connection._send(struct.pack("!i", len(frame)) + frame[:-2])
            _record(trace, "partial frame sent")
            time.sleep(30)
            return

        args, t0_ns = payload
        if mode == "progress":
            for _ in range(5):
                time.sleep(0.16)
                connection.send(("PROGRESS", request_id, None))
        result = _result(args, request_id=request_id, t0_ns=t0_ns, on_progress=lambda: None)
        if mode == "wrong-request":
            result = replace(result, request_id="different-request")
        connection.send(("RESULT", request_id, result))
        assert connection.recv() == ("STOP", None, None)
        _record(trace, "stop")


def _record(path, value):
    with path.open("a", encoding="utf-8") as log:
        log.write(f"{value}\n")


def _wait_for_trace(path, text):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if path.exists() and text in path.read_text(encoding="utf-8"):
            return True
        time.sleep(0.01)
    return False


def _assert_exited(pid):
    assert pid not in {child.pid for child in multiprocessing.active_children()}
    if sys.platform != "win32":
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
        return

    import _winapi

    try:
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    except OSError as error:
        assert error.winerror == 87  # Windows has already discarded the process.
    else:
        try:
            assert _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_OBJECT_0
        finally:
            _winapi.CloseHandle(handle)


@pytest.fixture
def protocol(monkeypatch, tmp_path):
    trace = tmp_path / "child.txt"
    monkeypatch.setattr(worker, "_worker_main", _protocol_child)
    monkeypatch.setattr(worker, "_READY_TIMEOUT", 5)
    monkeypatch.setattr(worker, "_PROGRESS_TIMEOUT", 0.5)
    monkeypatch.setattr(worker, "_STOP_TIMEOUT", 0.1)
    monkeypatch.setenv("STRATLAB_WORKER_TEST_TRACE", str(trace))

    def configure(mode):
        monkeypatch.setenv("STRATLAB_WORKER_TEST_MODE", mode)
        return trace

    return configure


@pytest.fixture
def one_shot(tmp_path):
    trace = tmp_path / "fallback.txt"
    cmd = [
        sys.executable,
        "-c",
        "from pathlib import Path; import sys; "
        "with_file = Path(sys.argv[1]).open('a'); with_file.write('run\\n'); "
        "with_file.close(); sys.exit(6)",
        str(trace),
    ]
    return cmd, trace


def _run(session, cmd, request_id="run", *, provider="openai", no_llm=False):
    return session.run(
        Namespace(provider=provider, no_llm=no_llm),
        cmd,
        request_id=request_id,
        t0_ns=100,
    )


def test_reuses_pid_and_reaps_each_provider_before_spawning(monkeypatch, one_shot):
    monkeypatch.setattr(worker, "_worker_main", _simulation_child)
    cmd, fallback = one_shot

    with worker.PersistentSimulationWorker() as session:
        first = _run(session, cmd, "first")
        second = _run(session, cmd, "second")
        assert first.worker_pid == second.worker_pid
        assert first.worker_pid != os.getpid()
        assert second == replace(first, request_id="second")
        assert second.process_status == 0
        assert second.provider == "openai"
        assert second.lap_status_counts == {"OK": 1, "ERROR": 0, "DNF": 0, "INCOMPLETE": 0}
        assert (second.t0_ns, second.t1_ns, second.t2_ns) == (100, 101, 102)

        for provider, no_llm, expected in [
            ("lmstudio", False, "lmstudio"),
            ("openai", False, "openai"),
            ("openai", True, None),
            ("openai", False, "openai"),
        ]:
            previous_pid = second.worker_pid
            process_factory = session._context.Process

            def check_reaped_before_spawn(**kwargs):
                _assert_exited(previous_pid)
                return process_factory(**kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(session._context, "Process", check_reaped_before_spawn)
                second = _run(session, cmd, provider=provider, no_llm=no_llm)
            assert second.worker_pid != previous_pid
            assert second.process_status == 0
            assert second.provider == expected

    _assert_exited(second.worker_pid)
    session.close()  # Closing an already reaped worker is safe.
    assert not fallback.exists()


def test_chatgpt_worker_restarts_for_each_changed_selection(monkeypatch, one_shot):
    monkeypatch.setattr(worker, "_worker_main", _simulation_child)
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "a" * 64)
    monkeypatch.setenv("F1_CHATGPT_MODEL", "synthetic-model")
    cmd, fallback = one_shot

    with worker.PersistentSimulationWorker() as session:
        first = _run(session, cmd, provider="chatgpt")
        same = _run(session, cmd, provider="chatgpt")
        assert first.process_status == same.process_status == 0
        assert first.worker_pid == same.worker_pid

        for key, value in (
            ("F1_CHATGPT_MODEL", "another-synthetic-model"),
            ("F1_CHATGPT_CONNECTION_ID", "b" * 64),
        ):
            previous_pid = same.worker_pid
            monkeypatch.setenv(key, value)
            same = _run(session, cmd, provider="chatgpt")
            assert same.process_status == 0
            assert same.worker_pid != previous_pid
            _assert_exited(previous_pid)

    _assert_exited(same.worker_pid)
    assert not fallback.exists()


def test_chatgpt_worker_startup_failure_has_no_fallback(monkeypatch, one_shot):
    monkeypatch.setenv("F1_CHATGPT_CONNECTION_ID", "a" * 64)
    monkeypatch.setenv("F1_CHATGPT_MODEL", "synthetic-model")
    cmd, fallback = one_shot

    def fail_start(_process):
        raise OSError("synthetic worker startup failure")

    monkeypatch.setattr(worker, "_start_process", fail_start)
    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd, provider="chatgpt")

    assert result.process_status == 1
    assert result.provider == "chatgpt"
    assert not result.used_fallback
    assert not fallback.exists()


def test_ready_timeout_runs_one_fallback_and_reaps_child(protocol, monkeypatch, one_shot):
    trace = protocol("no-ready")
    monkeypatch.setattr(worker, "_READY_TIMEOUT", 4)
    cmd, fallback = one_shot

    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd)

    pid, stop = trace.read_text().splitlines()
    assert stop == "stop"
    _assert_exited(int(pid.removeprefix("pid=")))
    assert fallback.read_text().splitlines() == ["run"]
    assert result == RunResult(
        request_id="run",
        process_status=6,
        provider="openai",
        lap_status_counts=None,
        prewarm_succeeded=None,
        worker_healthy=None,
        t0_ns=100,
        t1_ns=None,
        t2_ns=None,
        worker_pid=None,
        used_fallback=True,
        fallback_started=True,
    )


def test_keyboard_interrupt_during_fallback_reaps_both_children(protocol, monkeypatch, tmp_path):
    trace = protocol("bad-ready")
    fallback = tmp_path / "fallback-pid"
    cmd = [
        # Windows venv launchers add a second process. Exercise an interrupt
        # while subprocess.run is waiting on the actual Python process.
        sys._base_executable,
        "-I",
        "-c",
        "from pathlib import Path; import os, sys, time; "
        "Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(30)",
        str(fallback),
    ]
    communicate = subprocess.Popen.communicate

    def interrupt_running_fallback(process, *args, **kwargs):
        if process.args == cmd:
            assert _wait_for_trace(fallback, str(process.pid))
            raise KeyboardInterrupt
        return communicate(process, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupt_running_fallback)
    with worker.PersistentSimulationWorker() as session:
        with pytest.raises(KeyboardInterrupt):
            _run(session, cmd)
        assert session._process is None
        worker_pid, stop = trace.read_text().splitlines()
        assert stop == "stop"
        _assert_exited(int(worker_pid.removeprefix("pid=")))
        _assert_exited(int(fallback.read_text()))


def test_process_start_error_runs_one_fallback(monkeypatch, one_shot):
    cmd, fallback = one_shot

    def fail_start(_process):
        raise OSError("local spawn failure")

    with worker.PersistentSimulationWorker() as session:
        monkeypatch.setattr(type(session._context.Process()), "start", fail_start)
        result = _run(session, cmd)

    assert result.used_fallback
    assert result.process_status == 6
    assert fallback.read_text().splitlines() == ["run"]


def test_fallback_child_inherits_offline_provider_and_socket_guards(monkeypatch, tmp_path):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    for channel in ("network", "guards", "constructors", "http", "progress"):
        (evidence_dir / f"{channel}.jsonl").touch()
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join(filter(None, (str(OFFLINE_GUARD_DIR), os.environ.get("PYTHONPATH", "")))),
    )
    monkeypatch.setenv("F1_WORKER_EVIDENCE_DIR", str(evidence_dir))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    code = "\n".join(
        (
            "import httpx, socket",
            "from langchain_openai import ChatOpenAI",
            "ChatOpenAI(model='gpt-4.1-mini')",
            "requests = (",
            "    ('https://api.openai.com/v1/chat/completions', 'test-key'),",
            "    ('http://localhost:1234/v1/chat/completions', 'lm-studio'),",
            ")",
            "for url, token in requests:",
            "    response = httpx.post(url, headers={'Authorization': f'Bearer {token}'}, "
            "json={'model': 'gpt-4.1-mini'})",
            "    assert response.status_code == 200",
            "with socket.socket() as sock:",
            "    attempts = (lambda: socket.getaddrinfo('localhost', 1234),",
            "                lambda: socket.create_connection(('127.0.0.1', 1234)),",
            "                lambda: sock.connect(('127.0.0.1', 1234)))",
            "    for attempt in attempts:",
            "        try:",
            "            attempt()",
            "        except OSError as error:",
            "            assert 'Live network access is disabled' in str(error)",
            "        else:",
            "            raise AssertionError('a fallback socket escaped its guard')",
        )
    )

    session = worker.PersistentSimulationWorker()

    def fail_worker_start(_provider, _plan_selection):
        raise worker._WorkerError("force the one-shot fallback")

    monkeypatch.setattr(session, "_ensure_worker", fail_worker_start)
    with session:
        result = session.run(
            Namespace(no_llm=False, provider="openai"),
            [sys.executable, "-c", code],
            request_id="fallback-network",
            t0_ns=100,
        )

    assert result.used_fallback is True
    assert result.fallback_started is True
    assert result.process_status == 0
    guards = [
        json.loads(line)
        for line in (evidence_dir / "guards.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    requests = [
        json.loads(line)
        for line in (evidence_dir / "http.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    blocked = [
        json.loads(line)
        for line in (evidence_dir / "network.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(guards) == 1
    fallback_pid = guards[0]["pid"]
    constructors = [
        json.loads(line)
        for line in (evidence_dir / "constructors.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [(event["pid"], event["model"]) for event in constructors] == [
        (fallback_pid, "gpt-4.1-mini")
    ]
    assert {event["pid"] for event in requests + blocked} == {fallback_pid}
    assert [event["host"] for event in requests] == ["api.openai.com", "localhost"]
    assert [event["model"] for event in requests] == ["gpt-4.1-mini", "gpt-4.1-mini"]
    assert [event["blocked"] for event in blocked] == [
        "getaddrinfo",
        "create_connection",
        "connect",
    ]


def test_fallback_launch_error_is_not_reported_as_a_process_exit(monkeypatch):
    from scripts.cli import runner

    def cannot_launch(_cmd):
        raise OSError("missing interpreter")

    monkeypatch.setattr(runner, "run_subprocess", cannot_launch)

    result = worker.PersistentSimulationWorker._run_fallback([], "openai", "request", 100)

    assert result.used_fallback is True
    assert result.fallback_started is False
    assert result.process_status == 1
    assert result.lap_status_counts is None


@pytest.mark.parametrize(
    "mode", ["silent-before-accepted", "silent-after-accepted", "wrong-request"]
)
def test_dispatch_failure_never_replays(mode, protocol, one_shot):
    trace = protocol(mode)
    cmd, fallback = one_shot

    started_at = time.monotonic()
    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd)
    assert time.monotonic() - started_at < 5
    pid, run, *_ = trace.read_text().splitlines()
    assert run == "run=run"
    _assert_exited(int(pid.removeprefix("pid=")))
    assert result.process_status != 0
    assert result.worker_healthy is False
    assert result.request_id == "run"
    assert not result.used_fallback
    assert not fallback.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="duplicates a Windows pipe handle")
def test_process_sentinel_detects_death_even_if_pipe_stays_open(
    protocol, one_shot, monkeypatch, caplog
):
    from contextlib import ExitStack
    from multiprocessing.connection import PipeConnection
    from multiprocessing.reduction import duplicate

    protocol("dead")
    monkeypatch.setattr(worker, "_PROGRESS_TIMEOUT", 15)
    cmd, fallback = one_shot

    started_at = time.monotonic()
    with ExitStack() as handles, worker.PersistentSimulationWorker() as session:
        pipe = session._context.Pipe

        def open_pipe():
            parent, child = pipe()
            handles.enter_context(PipeConnection(duplicate(child.fileno())))
            return parent, child

        monkeypatch.setattr(session._context, "Pipe", open_pipe)
        result = _run(session, cmd)

    assert time.monotonic() - started_at < 5
    assert "worker exited" in caplog.text
    assert result.process_status != 0
    assert result.worker_healthy is False
    assert not result.used_fallback
    assert not fallback.exists()
    _assert_exited(result.worker_pid)


def test_progress_extends_deadline_for_same_request(protocol, one_shot):
    trace = protocol("progress")
    cmd, fallback = one_shot

    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd, "long-run")

    assert result.process_status == 0
    assert result.request_id == "long-run"
    assert trace.read_text().splitlines() == [f"pid={result.worker_pid}", "run=long-run", "stop"]
    _assert_exited(result.worker_pid)
    assert not fallback.exists()


def test_partial_pipe_frame_retires_child_without_replay(protocol, one_shot, caplog):
    trace = protocol("partial-frame")
    cmd, fallback = one_shot

    started = time.monotonic()
    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd)
        _assert_exited(result.worker_pid)

    assert time.monotonic() - started < 5
    assert trace.read_text().splitlines() == [
        f"pid={result.worker_pid}",
        "run=run",
        "partial frame sent",
    ]
    expected = "pipe failed while waiting" if sys.platform == "win32" else "timed out waiting"
    assert f"{expected} for run progress" in caplog.text
    assert result.process_status != 0 and result.worker_healthy is False
    assert not result.used_fallback and not fallback.exists()


def test_error_during_run_send_never_replays(protocol, monkeypatch, one_shot):
    from multiprocessing import connection as ipc

    trace = protocol("silent-before-accepted")
    cmd, fallback = one_shot
    pipe_type = ipc.PipeConnection if sys.platform == "win32" else ipc.Connection
    send = pipe_type.send

    def send_then_disconnect(connection, message):
        send(connection, message)
        if message[0] == "RUN":
            assert _wait_for_trace(trace, "run=run")
            raise OSError("lost connection after sending RUN")

    monkeypatch.setattr(pipe_type, "send", send_then_disconnect)
    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd)

    assert result.process_status != 0
    assert result.worker_healthy is False
    assert not result.used_fallback
    assert not fallback.exists()
    _assert_exited(result.worker_pid)


def test_blocked_run_send_expires_and_is_never_replayed(protocol, one_shot, caplog):
    trace = protocol("not-reading")
    cmd, fallback = one_shot
    # Fill the Pipe even though the peer remains alive.
    args = Namespace(provider="openai", no_llm=False, padding="x" * (1024 * 1024))

    started_at = time.monotonic()
    with worker.PersistentSimulationWorker() as session:
        result = session.run(args, cmd, request_id="blocked-send", t0_ns=100)

    assert time.monotonic() - started_at < 5
    assert "timed out sending RUN" in caplog.text
    assert trace.read_text().splitlines() == [f"pid={result.worker_pid}"]
    assert result.process_status != 0
    assert result.worker_healthy is False
    assert not result.used_fallback
    assert not fallback.exists()
    _assert_exited(result.worker_pid)


@pytest.mark.parametrize(
    ("mode", "event"), [("no-ready", "pid="), ("silent-after-accepted", "run=run")]
)
def test_cancellation_reaps_child_without_fallback(mode, event, protocol, monkeypatch, one_shot):
    trace = protocol(mode)
    monkeypatch.setattr(worker, "_PROGRESS_TIMEOUT", 10)
    cmd, fallback = one_shot

    def interrupt_parent():
        if _wait_for_trace(trace, event):
            _thread.interrupt_main()

    interrupt = Thread(target=interrupt_parent)
    interrupt.start()
    try:
        with worker.PersistentSimulationWorker() as session:
            with pytest.raises(KeyboardInterrupt):
                _run(session, cmd)
            pid = trace.read_text().splitlines()[0]
            _assert_exited(int(pid.removeprefix("pid=")))
    finally:
        interrupt.join(timeout=6)

    assert not fallback.exists()


def test_cancellation_inside_start_reaps_new_child(monkeypatch, one_shot):
    monkeypatch.setattr(worker, "_worker_main", _simulation_child)
    cmd, fallback = one_shot
    pids = []

    with worker.PersistentSimulationWorker() as session:
        process_type = session._context.Process
        start = process_type.start

        def start_then_interrupt(process):
            start(process)
            pids.append(process.pid)
            _thread.interrupt_main()

        monkeypatch.setattr(process_type, "start", start_then_interrupt)
        with pytest.raises(KeyboardInterrupt):
            _run(session, cmd)
        (pid,) = pids
        _assert_exited(pid)
    assert not fallback.exists()


@pytest.mark.parametrize(
    ("request_id", "status"), [("fail", 1), ("interrupt", 130), ("unhealthy", 0)]
)
def test_child_reports_failure_and_retires(monkeypatch, one_shot, request_id, status):
    monkeypatch.setattr(worker, "_worker_main", _simulation_child)
    cmd, fallback = one_shot

    with worker.PersistentSimulationWorker() as session:
        result = _run(session, cmd, request_id)
        assert result.process_status == status
        assert result.worker_healthy is False
        _assert_exited(result.worker_pid)
        recovered = _run(session, cmd)
        assert recovered.worker_pid != result.worker_pid
        assert recovered.process_status == 0

    _assert_exited(recovered.worker_pid)
    assert not fallback.exists()


@pytest.mark.parametrize("entry", ["script", "installed"])
def test_worker_can_spawn_from_cli_entry_point(entry, tmp_path):
    # The profile hook invokes a fake-backed run from the real launcher stack.
    # It runs once in the parent and is absent while spawn imports __main__.
    (tmp_path / "sitecustomize.py").write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "from test_worker import _install_fake_simulation, _run\n"
        "from scripts.cli.worker import PersistentSimulationWorker\n"
        "assert 'scripts.cli.simulate' not in sys.modules\n"
        "if '--multiprocessing-fork' in sys.argv:\n"
        "    _install_fake_simulation()\n"
        "def on_main(frame, event, arg):\n"
        "    if event == 'call' and frame.f_code.co_name == 'main' and "
        "Path(frame.f_code.co_filename).name == 'f1_cli.py':\n"
        "        sys.setprofile(None)\n"
        "        with PersistentSimulationWorker() as session:\n"
        "            result = _run(session, [])\n"
        "            assert result.process_status == 0, result\n"
        "            print(f'worker-pid={result.worker_pid}')\n"
        "sys.setprofile(on_main)\n",
        encoding="utf-8",
    )
    launcher = [sys.executable, "scripts/f1_cli.py"]
    if entry == "installed":
        executable = Path(sys.executable).with_name("f1-strat.exe")
        if not executable.is_file():
            pytest.skip("this Python environment has no installed f1-strat console script")
        launcher = [str(executable)]
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            part
            for part in (
                str(tmp_path),
                str(ROOT),
                str(Path(__file__).parent),
                os.environ.get("PYTHONPATH"),
            )
            if part
        ),
    }

    result = subprocess.run(
        [*launcher, "--version"], env=env, cwd=ROOT, capture_output=True, text=True, timeout=40
    )

    assert result.returncode == 0, (result.stdout, result.stderr)
    stdout = result.stdout.splitlines()
    pid_line, version_line = stdout
    assert pid_line.startswith("worker-pid=")
    assert version_line.startswith("f1-strat ")
    _assert_exited(int(pid_line.removeprefix("worker-pid=")))
