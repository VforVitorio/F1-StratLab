"""Both Telemetry lap-state producers preserve a missing car number."""

import ast
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[2] / "src/telemetry/backend"


def _driver_number_values(function: ast.FunctionDef) -> list[ast.expr]:
    return [
        value
        for node in ast.walk(function)
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant) and key.value == "driver_number"
    ]


@pytest.mark.skipif(not _BACKEND.is_dir(), reason="src/telemetry not initialised")
def test_neither_lap_state_producer_defaults_the_car_number_to_zero():
    files = ("services/strategy_data.py", "api/v1/endpoints/strategy.py")
    producers = ("get_lap_state", "_build_lap_state_from_row")
    for path, producer in zip(files, producers, strict=True):
        tree = ast.parse((_BACKEND / path).read_text(encoding="utf-8"))
        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == producer
        )
        (value,) = _driver_number_values(function)
        assert isinstance(value, ast.Call) and isinstance(value.func, ast.Name), producer
        assert value.func.id == "_int_or_none", producer
        assert len(value.args) == 1 and not value.keywords, producer
        (lookup,) = value.args
        assert isinstance(lookup, ast.Call) and isinstance(lookup.func, ast.Attribute), producer
        assert lookup.func.attr == "get" and not lookup.keywords, producer
        assert [ast.literal_eval(arg) for arg in lookup.args] == ["DriverNumber"], producer
