"""The same two pages, over http on loopback (`src/pitwall/webserver.py`).

Additive to the pywebview windows, which remain the product. The 2026-08-07
decision that PITWALL is a desktop surface killed the FastAPI relay because a
browser cannot open a raw TCP socket - but the host already holds that socket,
so handing the same payload to a browser costs a small server rather than a
backend.

What these pin is the part that is easy to get wrong in a hurry: the payload a
browser gets is the SAME sequenced payload a window gets, a request can never
name a file, and nothing here listens beyond the loopback interface.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from src.pitwall.config import WINDOWS, window_arguments, window_target
from src.pitwall.host import PitwallHost
from src.pitwall.webserver import BROWSER_HOST, BrowserServer
from tests.surfaces.fake_stream_client import FakeStreamClient


@pytest.fixture(scope="module")
def bundle(tmp_path_factory: pytest.TempPathFactory) -> Path:
    dist = tmp_path_factory.mktemp("pitwall-dist")
    (dist / "assets").mkdir()
    (dist / "data.html").write_text("<html>data</html>", encoding="utf-8")
    (dist / "agents.html").write_text("<html>agents</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


@pytest.fixture(scope="module")
def source() -> PitwallHost:
    tick = {"seq": 7, "arcade": {"gp_name": "Melbourne", "year": 2025, "lap": 23}}
    return PitwallHost(FakeStreamClient(tick), window_count=2)


@pytest.fixture(scope="module")
def served(bundle: Path, source: PitwallHost):
    """Serve the same bundle and fixed tick for the read-only HTTP cases."""
    server = BrowserServer(bundle, source, port=0)
    url = server.start()
    assert url, "the server must come up on a real bundle"
    try:
        yield url.rstrip("/")
    finally:
        server.stop()


def _get(url: str) -> tuple[int, str, str]:
    # Local requests must bypass workstation proxy settings.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=5) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read().decode()


def test_the_bundle_is_served_including_the_root(served: str):
    for route, expected in (("/data.html", "data"), ("/agents.html", "agents"), ("/", "data")):
        status, content_type, body = _get(served + route)
        assert status == 200 and expected in body, f"{route} served {body!r}"
        assert content_type == "text/html", f"{route} served as {content_type}"
    assert _get(served + "/assets/app.js")[1] == "text/javascript"


def test_a_browser_gets_the_same_sequenced_payload_a_window_gets(served: str, source: PitwallHost):
    status, content_type, body = _get(served + "/api/tick?since=-1")
    tick = json.loads(body)
    assert status == 200 and content_type == "application/json"
    assert tick == source.get_tick(-1)
    assert tick["seq"] == 7 and tick["arcade"]["lap"] == 23
    assert json.loads(_get(served + "/api/tick?since=7")[2]) is None

    _, _, body = _get(served + "/api/agents?since=-1")
    view = json.loads(body)
    assert view == source.get_agents_view(-1)
    assert view["header"]["session"] == "Melbourne · 2025"


def test_the_agents_route_carries_the_connection_the_caller_holds(served: str):
    """The browser is the SECOND consumer, so the query string is load-bearing.

    `/api/agents` takes two things the caller holds, not one: the sequence and
    the connection label it last rendered. The second is what lets a browser on
    `/agents.html` learn the producer died after the window beside it already
    has - with the state kept host-side instead, whichever polled first consumed
    the transition and the other kept a green chip on a dead race forever (#950).

    Dropping `&connection=` from the route would leave the parameter always
    `None`, which reads as "I hold nothing" and is silently generous rather than
    visibly broken. This is what fails then.
    """
    seen = json.loads(_get(served + "/api/agents?since=-1")[2])
    seq = seen["seq"]
    held = seen["header"]["connection"]

    # Same sequence, same label: nothing to say.
    assert json.loads(_get(served + f"/api/agents?since={seq}&connection={held}")[2]) is None

    # Same sequence, a label this caller has NOT rendered: it must be told.
    assert (
        json.loads(_get(served + f"/api/agents?since={seq}&connection=Disconnected")[2]) is not None
    )


def test_a_junk_since_is_treated_as_having_seen_nothing(served: str):
    """A URL typed by hand is not a reason to 500 - it is a reason to answer."""
    assert json.loads(_get(served + "/api/tick?since=nonsense")[2])["seq"] == 7
    assert json.loads(_get(served + "/api/tick")[2])["seq"] == 7


def test_a_request_can_never_name_a_file(served: str):
    """The bundle is read into memory at startup and served from a dict.

    `serve-dist.mjs` learned this twice - a URL can carry `../`, which CodeQL
    called a path injection, and the `stat`-per-entry version that replaced it
    was a filesystem race. Reading the tree once removes the question rather
    than guarding it, so these are 404s and not near-misses.
    """
    for attempt in ("/../pyproject.toml", "/..%2fpyproject.toml", "/assets/../../secret"):
        with pytest.raises(urllib.error.HTTPError) as caught:
            _get(served + attempt)
        assert caught.value.code == 404, f"{attempt} returned {caught.value.code}"


def test_it_listens_on_loopback_only(served: str):
    """The broadcast carries a whole race's live state and there is no auth.

    Asserted on the URL the server reports, which is the address it bound.
    """
    assert served.startswith(f"http://{BROWSER_HOST}:"), served
    assert BROWSER_HOST == "127.0.0.1"


def test_no_bundle_means_no_server_rather_than_a_crash(tmp_path: Path, source: PitwallHost):
    """`f1-arcade` spawns PITWALL; a missing build must not take the arcade
    down with it. `__main__` already refuses to open windows in that case."""
    assert BrowserServer(tmp_path / "nothing", source, port=0).start() is None
    empty = tmp_path / "empty"
    empty.mkdir()
    assert BrowserServer(empty, source, port=0).start() is None


# --- Where the OS windows point (#995) ---------------------------------------


def test_main_opens_the_served_windows_with_the_placed_geometry(
    bundle: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Fetch the exact URLs main passes to the toolkit while its server is alive."""
    from src.pitwall import __main__ as launcher

    screen = SimpleNamespace(width=1707, height=960)
    created = []

    def create_window(*, js_api, **arguments):
        created.append((js_api, arguments))
        return SimpleNamespace(events=SimpleNamespace(closed=mock.MagicMock()))

    def start_webview():
        assert len(created) == len(WINDOWS) == 2
        assert created[0][0] is created[1][0], "the windows must share the same host"
        for index, (spec, (_, arguments)) in enumerate(zip(WINDOWS, created, strict=True)):
            target = arguments["url"]
            assert target.startswith("http://127.0.0.1:") and target.endswith(spec.entry)
            assert "file:" not in target and "\\" not in target
            status, content_type, body = _get(target)
            assert status == 200 and content_type == "text/html"
            assert spec.key in body, f"{spec.key} served the wrong document: {body!r}"

            x, y, width, height = spec.place(index, screen.width, screen.height)
            assert arguments == {
                "title": spec.title,
                "url": target,
                "width": width,
                "height": height,
                "x": x,
                "y": y,
            }

    monkeypatch.delenv("F1_PITWALL_BROWSER_ONLY", raising=False)
    monkeypatch.setattr(launcher, "ui_dist", lambda: bundle)
    monkeypatch.setattr(launcher, "ui_is_built", lambda: True)
    monkeypatch.setattr(launcher, "ArcadeStreamClient", lambda *_: FakeStreamClient())
    monkeypatch.setattr(launcher, "BrowserServer", partial(BrowserServer, port=0))
    monkeypatch.setitem(
        sys.modules,
        "webview",
        SimpleNamespace(
            screens=[screen],
            create_window=create_window,
            start=start_webview,
        ),
    )

    assert launcher.main() == 0


def test_window_arguments_fall_back_to_the_file_with_no_server():
    for index, spec in enumerate(WINDOWS):
        assert window_arguments(spec, index, (1707, 960), None)["url"] == spec.url
        assert window_target(spec, None) == spec.url
        assert spec.url.endswith(spec.entry)


def test_a_port_it_cannot_bind_degrades_to_no_server_rather_than_a_crash(
    bundle: Path, source: PitwallHost
):
    """Inject a reserved-port error because a second bind can succeed on Windows."""

    def refuse(*_args, **_kwargs):
        raise OSError(10013, "An attempt was made to access a socket in a forbidden way")

    with mock.patch("src.pitwall.webserver.ThreadingHTTPServer", refuse):
        assert BrowserServer(bundle, source, port=0).start() is None


def test_browser_port_can_be_pinned_for_a_live_trace():
    env = os.environ.copy()
    env["F1_PITWALL_BROWSER_PORT"] = "58473"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from src.pitwall.webserver import BROWSER_PORT; print(BROWSER_PORT)",
        ],
        cwd=Path(__file__).resolve().parents[2],
        env=env,
        capture_output=True,
        check=True,
        text=True,
    )

    assert result.stdout.strip() == "58473"
