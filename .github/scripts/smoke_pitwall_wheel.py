"""Check that an installed release wheel serves both bundled PITWALL pages."""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

from src.pitwall.config import ui_dist, ui_is_built
from src.pitwall.webserver import BrowserServer

_PACKAGE_DIST = "src/pitwall/ui/dist/"
_PAGES = ("data.html", "agents.html")
_ASSET_REFERENCE = re.compile(r"(?:src|href)=[\"'](?:\./|/)?(assets/[^\"'?#]+)")


def main() -> None:
    wheel = Path(sys.argv[1])
    source_dist = Path(sys.argv[2])
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        page_paths = {_PACKAGE_DIST + page for page in _PAGES}
        missing_pages = sorted(page_paths - names)
        assert not missing_pages, f"wheel is missing PITWALL pages: {missing_pages}"

        pages = {
            path.removeprefix(_PACKAGE_DIST): archive.read(path).decode("utf-8")
            for path in page_paths
        }
        referenced = {
            reference for html in pages.values() for reference in _ASSET_REFERENCE.findall(html)
        }
        missing_assets = sorted(
            reference for reference in referenced if _PACKAGE_DIST + reference not in names
        )
        assert referenced, "the PITWALL pages do not reference any built assets"
        assert not missing_assets, f"wheel is missing PITWALL assets: {missing_assets}"
        assets = sorted(
            name.removeprefix(_PACKAGE_DIST)
            for name in names
            if name.startswith(_PACKAGE_DIST + "assets/") and not name.endswith("/")
        )
        assert assets, "wheel contains no PITWALL asset files"

    source_assets = sorted(
        path.relative_to(source_dist).as_posix()
        for path in (source_dist / "assets").rglob("*")
        if path.is_file()
    )
    assert assets == source_assets, "wheel asset files differ from the clean UI build"

    assert ui_is_built(), f"installed wheel has no usable PITWALL bundle at {ui_dist()}"
    assert Path(ui_dist()).resolve().is_relative_to(Path(sys.prefix).resolve()), (
        "PITWALL imported from outside the clean wheel environment"
    )
    server = BrowserServer(ui_dist(), source=None)
    base = server.start()
    assert base, "BrowserServer failed to start from the installed wheel's bundle"
    try:
        for path in (*_PAGES, *assets):
            with urlopen(urljoin(base, path), timeout=5) as response:
                assert response.status == 200, f"{path} returned HTTP {response.status}"
                assert response.read(), f"{path} returned an empty body"
    finally:
        server.stop()

    print(f"PITWALL wheel smoke passed: 2 pages and {len(assets)} assets served")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: smoke_pitwall_wheel.py <wheel> <source-dist>")
    main()
