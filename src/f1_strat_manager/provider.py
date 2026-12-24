"""Resolve a launch choice without loading credentials or opening a connection."""

import os

_LEGACY_PROVIDERS = ("openai", "lmstudio")
_LAUNCH_PROVIDERS = (*_LEGACY_PROVIDERS, "chatgpt")


class ProviderError(ValueError):
    """The requested LLM operation has no valid provider."""


def resolve_provider(explicit: str | None = None, *, no_llm: bool = False) -> str | None:
    """Resolve a provider for consumers that only support API or LM Studio."""
    return _resolve(explicit, no_llm, _LEGACY_PROVIDERS)


def resolve_launch_provider(explicit: str | None = None, *, no_llm: bool = False) -> str | None:
    """Honor disabled inference, then an explicit choice, then the loaded environment."""
    return _resolve(explicit, no_llm, _LAUNCH_PROVIDERS)


def _resolve(explicit: str | None, no_llm: bool, choices: tuple[str, ...]) -> str | None:
    if no_llm:
        return None
    provider = explicit if explicit is not None else os.getenv("F1_LLM_PROVIDER")
    if provider not in choices:
        options = " or ".join(f"F1_LLM_PROVIDER={choice}" for choice in choices)
        raise ProviderError(f"Select a provider. Set {options} in your environment or .env file.")
    return provider
