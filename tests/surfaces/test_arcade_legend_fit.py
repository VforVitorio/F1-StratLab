"""Check the controls legend against the space left by the real panels."""

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

import arcade
from src.arcade.app import F1ArcadeView
from src.arcade.config import DRIVER_BOX_GAP, DRIVER_BOX_HEIGHT, DRIVER_BOX_WIDTH
from src.arcade.overlays import (
    ControlsLegend,
    DriverInfoPanel,
    WeatherPanel,
    legend_mode,
    legend_span,
)


@pytest.fixture
def drawn_text(monkeypatch):
    labels = []

    @dataclass
    class Text:
        text: str
        x: float
        y: float

        def draw(self):
            labels.append(self.text)

    monkeypatch.setattr(arcade, "Text", lambda text, x, y, *args, **kwargs: Text(text, x, y))
    monkeypatch.setattr(WeatherPanel, "_draw_card", lambda self, top_y, height: None)
    return labels


@pytest.mark.parametrize("drivers", [("NOR",), ("NOR", "PIA")])
@pytest.mark.parametrize(("height", "full"), [(600, False), (720, True)])
def test_legend_uses_space_left_by_the_weather_and_driver_panels(drawn_text, drivers, height, full):
    weather = WeatherPanel()
    panel = DriverInfoPanel(
        20, 0, DRIVER_BOX_WIDTH, DRIVER_BOX_HEIGHT, [(code, (255, 255, 255)) for code in drivers]
    )
    legend = ControlsLegend()

    weather.draw({}, height)
    panel.set_top(weather.bottom_y - DRIVER_BOX_GAP)
    space = panel.bottom_y - legend.bottom
    drawn_text.clear()
    legend.draw(space)

    if full:
        assert weather.bottom_y == 500 and panel.bottom_y == 323
        assert space >= legend_span(len(legend.LINES))
        assert "CONTROLS" in drawn_text
        assert all(description in drawn_text for _, description in legend.LINES)
    else:
        assert space < legend_span(len(legend.LINES))
        assert drawn_text == ["C", "Controls"]


def test_c_toggles_the_full_legend_even_when_space_is_short(drawn_text):
    legend = ControlsLegend()
    view = SimpleNamespace(_controls_legend=legend)
    space = legend_span(len(legend.LINES)) - 1
    assert (legend.HINT_KEY, "Toggle this list") in legend.LINES

    F1ArcadeView.on_key_press(view, arcade.key.C, 0)
    legend.draw(space)
    assert "CONTROLS" in drawn_text

    F1ArcadeView.on_key_press(view, arcade.key.C, 0)
    drawn_text.clear()
    legend.draw(space)
    assert drawn_text == ["C", "Controls"]


def test_legend_at_exact_fit_or_without_a_panel_uses_full_list():
    rows = len(ControlsLegend.LINES)
    assert legend_mode(legend_span(rows), rows) == "full"
    assert legend_mode(legend_span(rows) - 1, rows) == "hint"
    assert legend_mode(None, rows) == "full"
