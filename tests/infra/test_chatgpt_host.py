"""Exercise the local preview and account contract over loopback HTTP."""

import http.client
import json
import socket
import threading
from contextlib import contextmanager
from functools import partial

import pytest

from src.f1_strat_manager import chatgpt_auth, chatgpt_host
from src.f1_strat_manager.chatgpt_credentials import CredentialError

_SAVED = "d" * 64
_NEW = "e" * 64


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    connect = socket.socket.connect
    lookup = socket.getaddrinfo

    def local_connect(sock, address):
        assert address[0] == "127.0.0.1"
        return connect(sock, address)

    def local_lookup(host, *args, **kwargs):
        assert host == "127.0.0.1"
        return lookup(host, *args, **kwargs)

    def unexpected(*args, **kwargs):
        pytest.fail("A real account or browser must not be accessed")

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setattr(socket, "getaddrinfo", local_lookup)
    monkeypatch.setattr(chatgpt_auth, "ChatGPTAuth", unexpected)
    monkeypatch.setattr("webbrowser.open", unexpected)


@pytest.fixture
def bundle(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>Chat bundle</html>", encoding="utf-8")
    (dist / "assets/app.js").write_text("const loaded = true;", encoding="utf-8")
    (dist / "favicon.png").write_bytes(b"fixture icon")
    (dist / "apple-touch-icon.png").write_bytes(b"fixture touch icon")
    (tmp_path / "private.js").write_text("private", encoding="utf-8")
    return dist


@contextmanager
def running_host(bundle, *, allow_login=False):
    with chatgpt_host._create_server(bundle, allow_login=allow_login, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def request(port, method, path, *, payload=None, headers=None, dispatch=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        client.request(method, path, body=payload, headers=headers or {})
        if dispatch is not None:
            dispatch()
        response = client.getresponse()
        return response.status, response.headers, response.read()
    finally:
        client.close()


def account_headers(port):
    return {
        "Origin": f"http://127.0.0.1:{port}",
        "X-StratLab": "1",
        "Content-Type": "application/json",
    }


def post(port, endpoint, content, headers=None):
    return request(
        port,
        "POST",
        f"/local/chatgpt/{endpoint}",
        payload=json.dumps(content),
        headers=account_headers(port) if headers is None else headers,
    )


def test_preview_serves_the_bundle_and_has_no_account_or_inference_access(bundle, capsys):
    with running_host(bundle) as port:
        status, headers, body = request(port, "GET", "/chat?source=preview")
        assert (status, body) == (200, b"<html>Chat bundle</html>")
        assert headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert "connect-src 'self'" in headers["Content-Security-Policy"]
        assert "font-src 'self' data:" in headers["Content-Security-Policy"]
        assert "Access-Control-Allow-Origin" not in headers
        assert request(port, "GET", "/favicon.png")[2] == b"fixture icon"
        assert request(port, "GET", "/apple-touch-icon.png")[2] == b"fixture touch icon"

        status, headers, body = request(port, "GET", "/assets/app.js")
        assert (status, headers["Content-Type"], body) == (
            200,
            "text/javascript",
            b"const loaded = true;",
        )
        for path in ("/assets/../index.html", "/assets/%2e%2e/private.js", "/assets/missing.js"):
            assert request(port, "GET", path)[0] == 404

        status, _, body = request(port, "GET", "/api/v1/chat/health")
        assert status == 200 and json.loads(body)["status"] == "disabled"
        assert request(port, "GET", "/api/v1/chat/models")[0] == 404
        assert request(port, "POST", "/api/v1/chat/tool-message-stream")[0] == 404
        status, headers, body = post(port, "status", {})
        assert (status, json.loads(body)) == (200, {"accounts": [], "preview": True})
        assert headers["Cache-Control"] == "no-store"
        assert post(port, "consent", {"id": None})[0] == 403
    assert capsys.readouterr() == ("", "")


def test_account_requests_validate_host_origin_headers_and_json_before_consent(bundle):
    with chatgpt_host._create_server(bundle, allow_login=True, port=0) as server:
        # Queue each complete request before dispatch. The early POST guards can
        # otherwise close the socket between HTTPConnection's two writes on Windows.
        server.timeout = 5
        send = partial(request, server.server_port, dispatch=server.handle_request)
        expected = account_headers(server.server_port)
        endpoint = "/local/chatgpt/consent"
        assert send("GET", "/chat", headers={"Host": "foreign.example"})[0] == 403
        for header, value, expected_status in (
            ("Host", "localhost", 403),
            ("Origin", "null", 403),
            ("X-StratLab", "0", 403),
            ("Content-Type", "text/plain", 415),
        ):
            status, _, body = send(
                "POST",
                endpoint,
                payload=json.dumps({"id": None}),
                headers={**expected, header: value},
            )
            assert status == expected_status, header
            assert json.loads(body) == {"error": "Request rejected."}, header
        for content in ({"id": "../private"}, {"id": None, "token": "private"}, {"id": "a" * 1100}):
            assert send("POST", endpoint, payload=json.dumps(content), headers=expected)[0] == 400
        status, headers, _ = send("OPTIONS", endpoint, headers=expected)
        assert status == 501 and "Access-Control-Allow-Origin" not in headers


@pytest.mark.parametrize(
    ("saved", "requested", "failure", "expected_status", "opens_consent"),
    [
        (True, _SAVED, None, 200, True),
        (False, None, None, 200, True),
        (True, None, None, 409, False),
        (True, _NEW, None, 409, False),
        (True, _SAVED, chatgpt_auth.ChatGPTConsentDenied, 403, True),
        (True, _SAVED, chatgpt_auth.ChatGPTAuthError, 409, True),
        (True, _SAVED, CredentialError, 409, True),
        (True, _SAVED, chatgpt_auth.ChatGPTManualDisconnectRequired, 424, True),
    ],
)
def test_enabled_account_contract(
    bundle, monkeypatch, saved, requested, failure, expected_status, opens_consent
):
    class Auth:
        def __init__(self):
            self.accounts = [chatgpt_auth.Connection(_SAVED, False)] if saved else []
            self.calls = []

        def connections(self):
            return self.accounts + [chatgpt_auth.Connection("raw private data", True)]

        def connect(self, connection_id, *, force_consent):
            self.calls.append((connection_id, force_consent))
            if failure:
                raise failure("raw private data")
            connection = chatgpt_auth.Connection(connection_id or _NEW, True)
            self.accounts = [connection]
            return connection

    auth = Auth()
    monkeypatch.setattr(chatgpt_auth, "ChatGPTAuth", lambda: auth)
    with running_host(bundle, allow_login=True) as port:
        status, _, body = post(port, "status", {})
        accounts = [{"id": _SAVED, "authorized": False}] if saved else []
        assert (status, json.loads(body)) == (200, {"accounts": accounts, "preview": False})

        status, _, body = post(port, "consent", {"id": requested})
        assert status == expected_status
        assert b"raw private data" not in body
        assert auth.calls == ([(requested, True)] if opens_consent else [])
        if status == 424:
            assert json.loads(body) == {"error": "Disconnect the app in ChatGPT Settings."}
        if status == 200:
            selected = _SAVED if saved else _NEW
            assert json.loads(body) == {
                "accounts": [{"id": selected, "authorized": True}],
                "preview": False,
                "selected": selected,
            }
