"""Select a local ChatGPT account and model without carrying credentials."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .provider import ProviderError

if TYPE_CHECKING:
    from .chatgpt_responses import VisibleModel

_CONNECTION_ID = re.compile(r"[0-9a-f]{64}")
_MODEL_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


class PlanSelectionError(ProviderError):
    """The selected plan connection or model is missing or invalid."""


@dataclass(frozen=True)
class PlanSelection:
    """A non-secret local connection reference and account model slug."""

    connection_id: str
    model: str
    effort: str | None = None
    orchestrator_model: str | None = None
    orchestrator_effort: str | None = None

    def __post_init__(self) -> None:
        _validate_connection_id(self.connection_id)
        if not isinstance(self.model, str) or not _MODEL_SLUG.fullmatch(self.model):
            raise PlanSelectionError("Select a valid ChatGPT model slug in F1_CHATGPT_MODEL.")
        if self.orchestrator_model is not None and (
            not isinstance(self.orchestrator_model, str)
            or not _MODEL_SLUG.fullmatch(self.orchestrator_model)
        ):
            raise PlanSelectionError("Invalid F1_CHATGPT_ORCHESTRATOR_MODEL.")
        for level in (self.effort, self.orchestrator_effort):
            if level is not None and level not in EFFORTS:
                raise PlanSelectionError("Invalid ChatGPT reasoning effort.")

    def for_orchestrator(self) -> PlanSelection:
        """Use the specialist settings unless N31 has an independent selection."""
        if self.orchestrator_model is None and self.orchestrator_effort is None:
            return self
        return PlanSelection(
            self.connection_id, self.orchestrator_model or self.model, self.orchestrator_effort
        )


_selection: ContextVar[PlanSelection | None] = ContextVar("chatgpt_plan_selection", default=None)


def _validate_connection_id(connection_id: str) -> None:
    if not isinstance(connection_id, str) or not _CONNECTION_ID.fullmatch(connection_id):
        raise PlanSelectionError(
            "Select a valid ChatGPT connection ID in F1_CHATGPT_CONNECTION_ID."
        )


def require_plan_selection() -> PlanSelection:
    """Prefer a bound run, then explicit environment settings, then local preferences."""
    selection = _selection.get()
    if selection is not None:
        return selection
    connection_id = os.getenv("F1_CHATGPT_CONNECTION_ID")
    model = os.getenv("F1_CHATGPT_MODEL")
    if connection_id is None and model is None:
        from .chatgpt_credentials import CredentialError, CredentialStore

        try:
            saved = CredentialStore().selection()
        except CredentialError:
            raise PlanSelectionError("Cannot read the private ChatGPT selection.") from None
        if not saved:
            raise PlanSelectionError("Run f1-chatgpt to select an account and model.")
        return PlanSelection(**saved)
    if not connection_id or not model:
        raise PlanSelectionError("Set both F1_CHATGPT_CONNECTION_ID and F1_CHATGPT_MODEL.")
    return PlanSelection(
        connection_id,
        model,
        os.getenv("F1_CHATGPT_EFFORT"),
        os.getenv("F1_CHATGPT_ORCHESTRATOR_MODEL"),
        os.getenv("F1_CHATGPT_ORCHESTRATOR_EFFORT"),
    )


@contextmanager
def plan_scope(selection: PlanSelection) -> Iterator[None]:
    """Bind both fields to this context and restore the prior selection on exit.

    Workers can set their own scope or receive only these two values as
    F1_CHATGPT_CONNECTION_ID and F1_CHATGPT_MODEL in their launch environment.
    """
    if not isinstance(selection, PlanSelection):
        raise PlanSelectionError("A ChatGPT plan selection is required.")
    token = _selection.set(selection)
    try:
        yield
    finally:
        _selection.reset(token)


def list_plan_models(connection_id: str) -> list[VisibleModel]:
    """Fetch visible models for one connection on explicit request with a valid grant."""
    from .chatgpt_auth import auth_for
    from .chatgpt_responses import ChatGPTResponses, ChatGPTResponsesError

    _validate_connection_id(connection_id)
    models = ChatGPTResponses(auth_for(connection_id)).list_visible_models()
    if any(not _MODEL_SLUG.fullmatch(model.slug) for model in models):
        raise ChatGPTResponsesError("Invalid visible ChatGPT model slug")
    return models
