"""Resolve a launch choice without loading credentials or opening a connection."""

import os


class ProviderError(ValueError):
    """The requested LLM operation has no valid provider."""


def resolve_provider(explicit: str | None = None, *, no_llm: bool = False) -> str | None:
    """Honor disabled inference, then an explicit choice, then the loaded environment."""
    if no_llm:
        return None
    provider = explicit if explicit is not None else os.getenv("F1_LLM_PROVIDER")
    if provider not in ("openai", "lmstudio"):
        raise ProviderError(
            "Select a provider. Set F1_LLM_PROVIDER=openai or F1_LLM_PROVIDER=lmstudio "
            "in your environment or .env file."
        )
    return provider
