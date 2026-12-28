from types import SimpleNamespace

from scripts.measure_715_diagnostic import _attach_laps


def _record(lap: int, race: str = "Las Vegas") -> dict:
    return {
        "year": 2025,
        "race": race,
        "driver": "NOR",
        "lap": lap,
        "mandatory_stop_pending": "false",
        "rival_pending_true": 1,
        "rival_pending_false": 2,
        "rival_pending_unknown": 0,
        "deg_cost_known": True,
        "pit_minus_stay": -1.0,
        "stay_dominates": True,
    }


def test_diagnostic_joins_aliases_and_excludes_post_stop_laps():
    verdicts = [
        SimpleNamespace(
            year=2025, race=race, driver="NOR", actual_lap=30, bucket="no_call_in_window"
        )
        for race in ("Las_Vegas", "Miami_Gardens")
    ]
    records = [
        _record(24),
        _record(25),
        _record(29),
        _record(30),
        _record(35),
        _record(28, race="Miami"),
    ]
    vegas, miami = _attach_laps(records, verdicts)

    assert vegas["evaluated_laps"] == 2
    assert vegas["mandatory_stop_pending"]["false"] == 2
    assert vegas["rival_pending"]["true"] == 2
    assert miami["evaluated_laps"] == 1
