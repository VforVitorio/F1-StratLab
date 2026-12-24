"""Supervise a simulation child bound to a provider and optional plan selection."""

from __future__ import annotations

import logging
import multiprocessing
import signal
import sys
import time
from argparse import Namespace
from contextlib import suppress
from dataclasses import replace
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from queue import Empty, Queue
from threading import Thread, current_thread, main_thread
from types import FrameType
from typing import TYPE_CHECKING, TypeGuard

from scripts.cli.run_result import RunResult
from src.f1_strat_manager.plan_selection import PlanSelection, require_plan_selection
from src.f1_strat_manager.provider import resolve_launch_provider

if TYPE_CHECKING and sys.platform == "win32":
    from multiprocessing.connection import PipeConnection

    _Pipe = Connection | PipeConnection
else:
    _Pipe = Connection

_READY_TIMEOUT = 30.0
_PROGRESS_TIMEOUT = 30.0 * 60
_STOP_TIMEOUT = 2.0
_SIGNAL_POLL_INTERVAL = 0.1
_LOG = logging.getLogger(__name__)


class _WorkerError(RuntimeError):
    """Report a broken connection or protocol to the supervisor."""


def _selected_provider(args: Namespace) -> str | None:
    return resolve_launch_provider(args.provider, no_llm=args.no_llm)


def _run_in_child(
    pipe: _Pipe,
    provider: str | None,
    plan_selection: PlanSelection | None,
    request_id: str,
    args: Namespace,
    t0_ns: int,
) -> bool:
    def progress(*_args: object, **_kwargs: object) -> None:
        pipe.send(("PROGRESS", request_id, None))

    try:
        if _selected_provider(args) != provider:
            raise _WorkerError("RUN requested a different provider")
        if provider == "chatgpt" and (
            plan_selection is None or getattr(args, "plan_selection", None) != plan_selection
        ):
            raise _WorkerError("RUN requested a different ChatGPT selection")

        pipe.send(("ACCEPTED", request_id, None))
        from scripts.cli.simulate import run_simulation_result

        result = run_simulation_result(
            args, request_id=request_id, t0_ns=t0_ns, on_progress=progress
        )
    except KeyboardInterrupt:
        pipe.send(("FAILED", request_id, 130))
    except Exception as error:
        # Keep the error class for diagnosis without copying provider exception text.
        _LOG.warning("Simulation raised %s in the worker.", type(error).__name__)
        pipe.send(("FAILED", request_id, 1))
    else:
        pipe.send(("RESULT", request_id, result))
        return result.worker_healthy is not False and result.process_status != 130
    return False


def _worker_main(pipe: _Pipe, provider: str | None, plan_selection: PlanSelection | None) -> None:
    with pipe, suppress(EOFError, OSError, KeyboardInterrupt):
        pipe.send(("READY", None, None))
        while True:
            kind, request_id, payload = pipe.recv()
            if kind == "STOP":
                return
            if kind != "RUN":
                raise _WorkerError("Expected RUN or STOP")
            args, t0_ns = payload
            if not _run_in_child(pipe, provider, plan_selection, request_id, args, t0_ns):
                return


def _start_process(process: BaseProcess) -> None:
    # On Windows Ctrl+C can arrive after CreateProcess but before start() has
    # published the child handle. Defer SIGINT until the parent can reap it.
    if current_thread() is not main_thread():
        process.start()
        return

    previous_handler = signal.getsignal(signal.SIGINT)
    if not callable(previous_handler):
        process.start()
        return

    interrupted = False

    def defer_interrupt(_signum: int, _frame: FrameType | None) -> None:
        nonlocal interrupted
        interrupted = True

    signal.signal(signal.SIGINT, defer_interrupt)
    try:
        process.start()
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        if interrupted:
            previous_handler(signal.SIGINT, None)


def _send(pipe: _Pipe, process: BaseProcess, message: tuple, deadline: float, stage: str) -> None:
    # A full Windows Pipe can block send() until the child reads it. Closing the
    # pipe and reaping the child on failure also releases the pending write.
    failure: Exception | None = None

    def write_message() -> None:
        nonlocal failure
        try:
            pipe.send(message)
        except Exception as error:
            failure = error

    sender = Thread(target=write_message, daemon=True)
    try:
        sender.start()
    except RuntimeError as error:
        raise _WorkerError(f"Could not start sending {stage} to the simulation worker") from error
    while sender.is_alive():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _WorkerError(f"Simulation worker timed out sending {stage}")
        if process.exitcode is not None:
            raise _WorkerError(f"Simulation worker exited while sending {stage}")
        sender.join(min(remaining, _SIGNAL_POLL_INTERVAL))
    if failure is not None:
        raise _WorkerError(f"Simulation worker could not send {stage}") from failure


def _receive(pipe: _Pipe, process: BaseProcess, deadline: float, stage: str) -> tuple:
    messages: Queue[tuple | BaseException] = Queue(maxsize=1)

    def read_message() -> None:
        try:
            message = pipe.recv()
        except BaseException as error:
            messages.put(error)
        else:
            messages.put(message)

    reader = Thread(target=read_message, daemon=True)
    try:
        reader.start()
    except RuntimeError as error:
        raise _WorkerError("Could not start reading from the simulation worker") from error

    while (remaining := deadline - time.monotonic()) > 0:
        # Bounded queue waits keep Ctrl+C and the process sentinel observable even
        # if the peer stops halfway through a framed Pipe message.
        try:
            message = messages.get(timeout=min(remaining, _SIGNAL_POLL_INTERVAL))
        except Empty:
            if process.exitcode is not None:
                raise _WorkerError(f"Simulation worker exited while waiting for {stage}")
            continue

        reader.join(timeout=_SIGNAL_POLL_INTERVAL)
        if isinstance(message, BaseException):
            raise _WorkerError(
                f"Simulation worker pipe failed while waiting for {stage}"
            ) from message
        if not isinstance(message, tuple) or len(message) != 3:
            raise _WorkerError("Invalid message from simulation worker")
        return message

    raise _WorkerError(f"Simulation worker timed out waiting for {stage}")


def _wait_for_result(
    pipe: _Pipe, process: BaseProcess, requested: RunResult, deadline: float
) -> RunResult:
    accepted = False
    while True:
        kind, request_id, payload = _receive(pipe, process, deadline, "run progress")
        if request_id != requested.request_id:
            raise _WorkerError("Simulation worker reply has the wrong request ID")
        if kind == "FAILED" and payload in (1, 130):
            return replace(requested, process_status=payload)
        if kind == "ACCEPTED" and not accepted:
            accepted = True
        elif kind == "PROGRESS" and accepted:
            deadline = time.monotonic() + _PROGRESS_TIMEOUT
        elif kind == "RESULT" and accepted and _matches_run(payload, requested):
            return payload
        else:
            raise _WorkerError("Unexpected simulation worker reply")


def _matches_run(result: object, requested: RunResult) -> TypeGuard[RunResult]:
    return (
        isinstance(result, RunResult)
        and result.request_id == requested.request_id
        and result.provider == requested.provider
        and result.t0_ns == requested.t0_ns
        and result.worker_pid == requested.worker_pid
        and not result.used_fallback
    )


def _failed_run(
    provider: str | None, request_id: str, t0_ns: int, worker_pid: int | None = None
) -> RunResult:
    return RunResult(
        request_id=request_id,
        process_status=1,
        provider=provider,
        lap_status_counts=None,
        prewarm_succeeded=None,
        worker_healthy=False,
        t0_ns=t0_ns,
        t1_ns=None,
        t2_ns=None,
        worker_pid=worker_pid,
        used_fallback=False,
    )


class PersistentSimulationWorker:
    """Reuse one child for sequential runs with the same provider and plan selection."""

    def __init__(self) -> None:
        self._context = multiprocessing.get_context("spawn")
        self._process: BaseProcess | None = None
        self._pipe: _Pipe | None = None
        self._provider: str | None = None
        self._plan_selection: PlanSelection | None = None

    def __enter__(self) -> PersistentSimulationWorker:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def run(
        self, args: Namespace, fallback_cmd: list[str], *, request_id: str, t0_ns: int
    ) -> RunResult:
        """Dispatch a validated selection with a startup fallback for legacy providers.

        KeyboardInterrupt propagates to the launcher after the child has stopped.
        """
        provider = _selected_provider(args)
        if provider == "chatgpt":
            selection = getattr(args, "plan_selection", None) or require_plan_selection()
            args = Namespace(**(vars(args) | {"provider": provider, "plan_selection": selection}))
        elif not args.no_llm and args.provider is None:
            args = Namespace(**(vars(args) | {"provider": provider}))
        try:
            return self._run_or_fallback(args, fallback_cmd, provider, request_id, t0_ns)
        except KeyboardInterrupt:
            self.close()
            raise

    def _run_or_fallback(
        self,
        args: Namespace,
        fallback_cmd: list[str],
        provider: str | None,
        request_id: str,
        t0_ns: int,
    ) -> RunResult:
        selection = args.plan_selection if provider == "chatgpt" else None
        try:
            self._ensure_worker(provider, selection)
        except (EOFError, OSError, _WorkerError) as error:
            self.close()
            if provider == "chatgpt":
                _LOG.warning("ChatGPT simulation worker startup failed (%s).", error)
                return _failed_run(provider, request_id, t0_ns)
            _LOG.warning(
                "Simulation worker startup failed (%s). Running the one-shot command.", error
            )
            return self._run_fallback(fallback_cmd, provider, request_id, t0_ns)

        return self._dispatch(args, request_id, t0_ns)

    def close(self) -> None:
        """Stop the worker and release its process and connection handles."""
        self._stop(cooperative=True)

    def _ensure_worker(self, provider: str | None, plan_selection: PlanSelection | None) -> None:
        if (
            self._process is not None
            and self._process.is_alive()
            and self._provider == provider
            and self._plan_selection == plan_selection
        ):
            return

        self.close()
        deadline = time.monotonic() + _READY_TIMEOUT
        self._pipe, child_pipe = self._context.Pipe()
        with child_pipe:
            process = self._context.Process(
                target=_worker_main, args=(child_pipe, provider, plan_selection)
            )
            self._process = process
            try:
                _start_process(process)
            except RuntimeError as error:
                raise _WorkerError("Could not start the simulation process") from error

        if _receive(self._pipe, process, deadline, "READY") != ("READY", None, None):
            raise _WorkerError("Simulation worker did not send READY")
        self._provider = provider
        self._plan_selection = plan_selection

    def _dispatch(self, args: Namespace, request_id: str, t0_ns: int) -> RunResult:
        pipe, process = self._pipe, self._process
        assert pipe is not None and process is not None
        requested = _failed_run(self._provider, request_id, t0_ns, worker_pid=process.pid)
        deadline = time.monotonic() + _PROGRESS_TIMEOUT
        sent = False
        try:
            # Crossing this line may deliver RUN even if send raises.
            _send(pipe, process, ("RUN", request_id, (args, t0_ns)), deadline, "RUN")
            sent = True
            result = _wait_for_result(pipe, process, requested, deadline)
        except KeyboardInterrupt:
            self._stop(cooperative=sent)
            raise
        except (EOFError, OSError, _WorkerError) as error:
            _LOG.warning("Simulation worker run failed (%s).", error)
            self._stop(cooperative=sent)
            return requested

        if result.worker_healthy is False or result.process_status == 130:
            self.close()
        return result

    @staticmethod
    def _run_fallback(
        cmd: list[str], provider: str | None, request_id: str, t0_ns: int
    ) -> RunResult:
        from scripts.cli.runner import run_subprocess

        started = False
        try:
            status = run_subprocess(cmd)
            started = True
        except OSError as error:
            _LOG.warning("Could not launch the one-shot command (%s).", error)
            status = 1
        return RunResult(
            request_id=request_id,
            process_status=status,
            provider=provider,
            lap_status_counts=None,
            prewarm_succeeded=None,
            worker_healthy=None,
            t0_ns=t0_ns,
            t1_ns=None,
            t2_ns=None,
            worker_pid=None,
            used_fallback=True,
            fallback_started=started,
        )

    def _stop(self, *, cooperative: bool) -> None:
        pipe, process = self._pipe, self._process
        self._pipe = None
        try:
            if process is not None and process.pid is not None and cooperative:
                deadline = time.monotonic() + _STOP_TIMEOUT
                if pipe is not None and process.is_alive():
                    with suppress(_WorkerError):
                        _send(pipe, process, ("STOP", None, None), deadline, "STOP")
                process.join(max(0.0, deadline - time.monotonic()))
        finally:
            if pipe is not None:
                pipe.close()
            if process is not None:
                _reap(process)
            self._process = None
            self._provider = None
            self._plan_selection = None


def _reap(process: BaseProcess) -> None:
    if process.pid is not None:
        if process.is_alive():
            process.terminate()
            process.join(_STOP_TIMEOUT)
        if process.is_alive():
            process.kill()
            process.join(_STOP_TIMEOUT)
        if process.is_alive():
            raise RuntimeError("Could not stop the simulation worker")
        process.join()
    process.close()
