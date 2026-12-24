"""Select the inference profile and scope terminal changes for one CLI run."""

import io
import os
import sys
import threading
import warnings
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dotenv import load_dotenv

from src.f1_strat_manager.plan_selection import PlanSelection, plan_scope, require_plan_selection
from src.f1_strat_manager.profiles import Profile, replay_profile
from src.f1_strat_manager.provider import resolve_launch_provider

_PROVIDER = "F1_LLM_PROVIDER"
_DOTENV_PATH = Path(__file__).resolve().parents[2] / ".env"


@dataclass(frozen=True)
class RunMode:
    """Carry the effective provider to the header and the profile to inference."""

    provider: str | None
    requested_profile: str | None = None

    @property
    def profile(self) -> Profile:
        """Return the shared inference engine's profile."""
        return replay_profile(no_llm=self.provider is None, requested=self.requested_profile)

    @property
    def label(self) -> str:
        """Return the mode shown in the CLI header."""
        if self.provider is None:
            return "no-LLM"
        return f"LLM · {self.provider}" + (" · fast" if self.profile == "fast" else "")


def _restore_env(key: str, previous: str | None) -> None:
    if previous is None:
        os.environ.pop(key, None)
    else:
        os.environ[key] = previous


def load_cli_env(path: Path, *, no_llm: bool) -> None:
    """Load CLI settings while preserving the previous provider in no-LLM mode."""
    previous_provider = os.environ.get(_PROVIDER)
    try:
        load_dotenv(path)
    finally:
        if no_llm:
            _restore_env(_PROVIDER, previous_provider)


def _set_utf8(stream: TextIO, cleanup: ExitStack) -> None:
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    encoding, errors = stream.encoding, stream.errors
    try:
        reconfigure(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return  # Some IDE and test capture streams cannot be reconfigured.
    cleanup.callback(reconfigure, encoding=encoding, errors=errors)


@contextmanager
def setup_run(
    *,
    no_llm: bool,
    provider: str | None = None,
    profile: str | None = None,
    plan_selection: PlanSelection | None = None,
    dotenv_path: Path = _DOTENV_PATH,
) -> Iterator[RunMode]:
    """Resolve the mode before importing agents and keep it active for the whole run.

    Enter after validation. The CLI owns the process environment and streams
    while this context is active, so invocations must be sequential.
    """
    previous_hook = threading.excepthook

    def filter_reader_error(args: threading.ExceptHookArgs) -> None:
        traceback = args.exc_traceback
        while args.exc_type is UnicodeDecodeError and traceback is not None:
            if traceback.tb_frame.f_code.co_name == "_readerthread":
                return
            traceback = traceback.tb_next
        previous_hook(args)

    with ExitStack() as cleanup:
        cleanup.callback(setattr, threading, "excepthook", previous_hook)
        threading.excepthook = filter_reader_error
        _set_utf8(sys.stdout, cleanup)
        _set_utf8(sys.stderr, cleanup)

        if no_llm:
            yield RunMode(provider=None)
            return

        cleanup.callback(_restore_env, _PROVIDER, os.environ.get(_PROVIDER))
        load_dotenv(dotenv_path, override=False)
        selected = resolve_launch_provider(provider)
        assert selected is not None  # Rich runs require a provider.
        if selected == "chatgpt":
            cleanup.enter_context(plan_scope(plan_selection or require_plan_selection()))
        os.environ[_PROVIDER] = selected
        yield RunMode(provider=selected, requested_profile=profile)


@contextmanager
def quiet_startup() -> Iterator[None]:
    """Suppress Python and native startup output for a bounded operation."""
    with ExitStack() as cleanup:
        cleanup.callback(_restore_env, "TQDM_DISABLE", os.environ.get("TQDM_DISABLE"))
        os.environ["TQDM_DISABLE"] = "1"
        devnull = cleanup.enter_context(open(os.devnull, "wb"))
        for fd in (1, 2):
            saved_fd = os.dup(fd)
            cleanup.callback(os.close, saved_fd)
            cleanup.callback(os.dup2, saved_fd, fd)
            os.dup2(devnull.fileno(), fd)
        cleanup.enter_context(redirect_stdout(io.StringIO()))
        cleanup.enter_context(redirect_stderr(io.StringIO()))
        cleanup.enter_context(warnings.catch_warnings())
        warnings.simplefilter("ignore")
        yield


def prewarm_agents(mode: RunMode) -> bool:
    """Warm the shared models and report whether every warmup completed."""
    try:
        with quiet_startup():
            from src.strategy.startup import prewarm_models

            if (
                mode.provider in ("openai", "lmstudio")
                and os.getenv("F1_STRAT_COMPUTE_WARMUP") == "1"
            ):
                prewarm_models(mode.profile, warm_nlp=True, compute=True)
            else:
                prewarm_models(mode.profile, warm_nlp=True)
    except Exception:
        # Match the PMV's best-effort warmup. Inference reports actual failures.
        return False
    return True
