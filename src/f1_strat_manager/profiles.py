"""Profile selection shared by replay surfaces without importing model weights."""

import os
from typing import Literal

Profile = Literal["rich", "fast", "no-llm"]
PROFILES = ("rich", "fast", "no-llm")


def replay_profile(*, no_llm: bool, requested: str | None = None) -> Profile:
    """Keep offline selection authoritative even with an online profile configured."""
    if no_llm:
        return "no-llm"
    choice = requested or os.getenv("F1_STRAT_PROFILE", "rich")
    if choice == "fast":
        return "fast"
    if choice == "rich":
        return "rich"
    raise ValueError("F1_STRAT_PROFILE must be rich or fast. Use --no-llm for offline runs.")
