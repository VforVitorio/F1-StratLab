"""Current draw.io pages may mention the Qt surface only as retired."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree

import pytest

_DIAGRAMS = Path(__file__).resolve().parents[2] / "documents/dev_docs/diagrams"
_LEGACY_SUFFIX = "_legacy.drawio"
_RETIRED = (
    "PySide6",
    "QApplication",
    "QMainWindow",
    "QThread",
    "pyqtSignal",
    "src.arcade.telemetry",
)

_ALL = sorted(_DIAGRAMS.rglob("*.drawio"))
_CURRENT = [path for path in _ALL if not path.name.endswith(_LEGACY_SUFFIX)]
_LEGACY = [path for path in _ALL if path.name.endswith(_LEGACY_SUFFIX)]


def _labels(path: Path) -> list[str]:
    """Read page names and actual cell labels, with a guard against compressed saves."""
    pages = ElementTree.parse(path).findall("./diagram")
    assert pages, f"{path.name} has no diagram pages"
    labels = []
    for page in pages:
        name = page.get("name", "")
        graph = page.find("mxGraphModel")
        assert graph is not None, f"{path.name}/{name} must be saved as uncompressed XML"
        cells = [cell.get("value", "") for cell in graph.iter("mxCell")]
        objects = [node.get("label", "") for node in graph.iter("object")]
        assert any(cells + objects), f"{path.name}/{name} exposes no cell labels"
        labels.extend([name, *cells, *objects])
    return [label for label in labels if "RETIRED" not in label]


def _retired_names(path: Path) -> set[str]:
    text = "\n".join(_labels(path))
    return {word for word in _RETIRED if word in text}


def test_the_folder_is_where_this_guard_thinks_it_is() -> None:
    assert len(_CURRENT) >= 10, f"only found {len(_CURRENT)} current diagrams under {_DIAGRAMS}"


@pytest.mark.parametrize("diagram", _CURRENT, ids=lambda path: path.name)
def test_no_current_diagram_names_the_retired_qt_surface(diagram: Path) -> None:
    named = _retired_names(diagram)
    assert not named, f"{diagram.name} still names {sorted(named)} outside a retired label"


def test_the_qt_legacy_diagram_still_carries_what_makes_it_legacy() -> None:
    (qt_legacy,) = [path for path in _LEGACY if "qt" in path.stem.lower()]
    assert _retired_names(qt_legacy), f"{qt_legacy.name} no longer documents the retired Qt surface"
