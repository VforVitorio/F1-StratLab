"""Pure decisions about which Arcade laps need strategy inference."""

from typing import Any

from src.strategy.inference.guard_rails import stop_is_admissible


def is_stale(lap: int, displayed_lap: int | None) -> bool:
    """Tolerate a one-lap lag, but skip decisions the viewer has passed."""
    return displayed_lap is not None and displayed_lap > lap + 1


def lap_skip_reason(driver_st: dict[str, Any]) -> str | None:
    """Distinguish retirement from missing measurements before inference."""
    if not driver_st:
        return "DNF"
    if driver_st.get("position") is None:
        return "incomplete lap (position is None)"
    if driver_st.get("tyre_life") is None:
        return "incomplete lap (tyre_life is None)"
    if driver_st.get("lap_time_s") is None:
        return "incomplete lap (lap_time is None)"
    return None


def _track_neutralisation_is_visible(lap_state: dict[str, Any]) -> bool:
    """Return whether raw own-car status conservatively signals SC or VSC."""
    weather = lap_state.get("weather") or {}
    track_status = str(weather.get("track_status") or "")
    return "4" in track_status or "6" in track_status


def wake_reason(
    lap_state: dict[str, Any],
    total_laps: int,
    *,
    sc_active: bool,
    manual_override: bool,
) -> str | None:
    """Return the reason to run this lap, or ``None`` for dormancy.

    The early check forecasts only the deterministic lap and tyre-age
    boundary. It never reads the next recorded row, so it cannot leak a
    later stop or a later track event into the current lap.
    """
    if manual_override:
        return "manual override"
    if sc_active:
        return "Safety Car/VSC tracker"
    if _track_neutralisation_is_visible(lap_state):
        return "track neutralisation"

    driver = lap_state.get("driver") or {}
    lap = int(lap_state.get("lap_number") or 0)
    compound = str(driver.get("compound") or "")
    tyre_life = int(driver.get("tyre_life"))
    if stop_is_admissible(lap, total_laps, compound, tyre_life):
        return "stop admissible"
    if lap < total_laps and stop_is_admissible(
        lap + 1,
        total_laps,
        compound,
        tyre_life + 1,
    ):
        return "early wake"
    return None
