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
        wheel_files = {
            name.removeprefix(_PACKAGE_DIST): archive.read(name)
            for name in names
            if name.startswith(_PACKAGE_DIST) and not name.endswith("/")
        }
        missing_pages = sorted(set(_PAGES) - wheel_files.keys())
        assert not missing_pages, f"wheel is missing PITWALL pages: {missing_pages}"

        source_files = {
            path.relative_to(source_dist).as_posix(): path.read_bytes()
            for path in source_dist.rglob("*")
            if path.is_file()
        }
        assert wheel_files == source_files, "wheel contents differ from the clean UI build"
        pages = {page: wheel_files[page].decode("utf-8") for page in _PAGES}
        for page, html in pages.items():
            referenced = set(_ASSET_REFERENCE.findall(html))
            missing_assets = sorted(
                reference for reference in referenced if reference not in wheel_files
            )
            assert referenced, f"{page} does not reference any built assets"
            assert not missing_assets, (
                f"wheel is missing assets referenced by {page}: {missing_assets}"
            )
        assets = sorted(name for name in wheel_files if name.startswith("assets/"))
        assert assets, "wheel contains no PITWALL asset files"

    assert ui_is_built(), f"installed wheel has no usable PITWALL bundle at {ui_dist()}"
    assert Path(ui_dist()).resolve().is_relative_to(Path(sys.prefix).resolve()), (
        "PITWALL imported from outside the clean wheel environment"
    )
    server = BrowserServer(ui_dist(), source=None)
    base = server.start()
    assert base, "BrowserServer failed to start from the installed wheel's bundle"
    try:
        for path, expected in wheel_files.items():
            with urlopen(urljoin(base, path), timeout=5) as response:
                assert response.status == 200, f"{path} returned HTTP {response.status}"
                assert response.read() == expected, f"{path} differs from the wheel's bytes"
    finally:
        server.stop()

    print(f"PITWALL wheel smoke passed: 2 pages and {len(assets)} assets served")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: smoke_pitwall_wheel.py <wheel> <source-dist>")
    main()
