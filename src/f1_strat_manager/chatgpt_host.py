"""Serve the local ChatGPT consent preview from the existing webapp build."""

from __future__ import annotations

import argparse
import json
import re
import socket
import threading
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

_IP = "127.0.0.1"
_PORT = 5187
_DIST = Path(__file__).resolve().parents[1] / "telemetry" / "webapp" / "dist"
_STATUS = "/local/chatgpt/status"
_CONSENT = "/local/chatgpt/consent"
_CONNECTION_ID = re.compile(r"[0-9a-f]{64}")
_ASSET = re.compile(r"/assets/([A-Za-z0-9_-][A-Za-z0-9_.-]*)")
_ICONS = {"/apple-touch-icon.png", "/favicon.png"}
_MIME = {
    ".css": "text/css",
    ".js": "text/javascript",
    ".png": "image/png",
    ".woff2": "font/woff2",
}
# The script hash permits the existing inline theme initialization in webapp/index.html.
_CSP = (
    "default-src 'none'; "
    "script-src 'self' 'sha256-nHyb00h757+a2VbjJrjiCCs0Wu7QnmLeAH9Gmnl1k3U='; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class _LoopbackServer(ThreadingHTTPServer):
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        # HTTPServer normally resolves a host name even for a numeric address.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def handle_error(self, request, client_address):
        # The default trace may contain private data from a failed request.
        return


def _valid_id(value: object) -> bool:
    return isinstance(value, str) and _CONNECTION_ID.fullmatch(value) is not None


def _account_request(path: str, selected: str | None) -> tuple[int, dict]:
    # Preview does not import the credential or authentication modules.
    from .chatgpt_auth import (
        ChatGPTAuth,
        ChatGPTAuthError,
        ChatGPTConsentDenied,
        ChatGPTManualDisconnectRequired,
    )
    from .chatgpt_credentials import CredentialError

    def account_status() -> dict:
        accounts = [
            {"id": account.connection_id, "authorized": bool(account.authorized)}
            for account in auth.connections()
            if _valid_id(account.connection_id)
        ]
        return {"accounts": accounts, "preview": False}

    try:
        auth = ChatGPTAuth()
        status = account_status()
        if path == _STATUS:
            return 200, status

        saved = {account["id"] for account in status["accounts"]}
        if (selected is None and saved) or (selected is not None and selected not in saved):
            return 409, {"error": "Select an existing ChatGPT connection."}
        connection = auth.connect(selected, force_consent=True)
        if not connection.authorized or not _valid_id(connection.connection_id):
            return 409, {"error": "ChatGPT plan authorization was not granted."}
        return 200, {**account_status(), "selected": connection.connection_id}
    except ChatGPTConsentDenied:
        return 403, {"error": "ChatGPT consent was denied."}
    except ChatGPTManualDisconnectRequired:
        return 424, {"error": "Disconnect the app in ChatGPT Settings."}
    except (ChatGPTAuthError, CredentialError, OSError):
        return 409, {"error": "The ChatGPT connection is unavailable."}


def _create_server(dist: Path, *, allow_login: bool = False, port: int = _PORT) -> _LoopbackServer:
    root = dist.parent.resolve() / dist.name
    if root.resolve() != root or not (root / "index.html").is_file():
        raise FileNotFoundError("Build src/telemetry/webapp before starting the local preview.")
    consent_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server: _LoopbackServer

        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def log_message(self, *_args):
            return

        def send_error(self, code, message=None, explain=None):
            self._json(code, {"error": "Request rejected."})

        def _respond(self, status: int, content_type: str, body: bytes):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", _CSP)
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            if self.command != "HEAD":
                with suppress(OSError):
                    self.wfile.write(body)

        def _json(self, status: int, value: dict):
            self._respond(status, "application/json", json.dumps(value).encode("utf-8"))

        def _expected_host(self) -> str:
            return f"{_IP}:{self.server.server_port}"

        def _valid_host(self) -> bool:
            return self.headers.get_all("Host") == [self._expected_host()]

        def do_GET(self):
            if not self._valid_host():
                self.send_error(403)
                return

            path = self.path.partition("?")[0]
            if path == "/api/v1/chat/health":
                self._json(
                    200,
                    {
                        "status": "disabled",
                        "lm_studio_reachable": False,
                        "message": "Inference is disabled on this local host.",
                        "models_available": None,
                    },
                )
                return

            if path in {"/chat", "/chat/"}:
                file = root / "index.html"
                content_type = "text/html; charset=utf-8"
            elif path in _ICONS or _ASSET.fullmatch(path):
                file = root / path[1:]
                content_type = _MIME.get(file.suffix)
            else:
                self.send_error(404)
                return

            try:
                if content_type and file.resolve() == file and file.is_file():
                    self._respond(200, content_type, file.read_bytes())
                    return
            except (OSError, RuntimeError):
                pass
            self.send_error(404)

        do_HEAD = do_GET

        def _read_json(self) -> dict | None:
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or self.headers.get_all("Transfer-Encoding"):
                return None
            if not re.fullmatch(r"[0-9]{1,4}", lengths[0]):
                return None
            length = int(lengths[0])
            if not 0 < length <= 1024:
                return None
            try:
                raw = self.rfile.read(length)
                if len(raw) != length:
                    return None
                body = json.loads(raw.decode("utf-8"))
            except (OSError, ValueError, RecursionError):
                return None
            return body if isinstance(body, dict) else None

        def do_POST(self):
            if not self._valid_host():
                self.send_error(403)
                return
            if self.path not in {_STATUS, _CONSENT}:
                self.send_error(404)
                return
            expected_origin = f"http://{self._expected_host()}"
            if self.headers.get_all("Origin") != [expected_origin] or self.headers.get_all(
                "X-StratLab"
            ) != ["1"]:
                self.send_error(403)
                return
            if (
                len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"
            ):
                self.send_error(415)
                return

            body = self._read_json()
            selected = None
            if self.path == _STATUS:
                valid_body = body == {}
            else:
                valid_body = body is not None and body.keys() == {"id"}
                if valid_body:
                    selected = body["id"]
                    valid_body = selected is None or _valid_id(selected)
            if not valid_body:
                self.send_error(400)
                return
            if not allow_login:
                if self.path == _STATUS:
                    self._json(200, {"accounts": [], "preview": True})
                else:
                    self._json(403, {"error": "ChatGPT consent is disabled in preview."})
                return

            if self.path == _STATUS:
                self._json(*_account_request(self.path, None))
                return
            if not consent_lock.acquire(blocking=False):
                self._json(409, {"error": "A ChatGPT consent request is already in progress."})
                return
            try:
                result = _account_request(self.path, selected)
            finally:
                consent_lock.release()
            self._json(*result)

    return _LoopbackServer((_IP, port), Handler)


def main() -> None:
    """Start the checkout-only host. Login requires an explicit flag."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-login", action="store_true", help="Enable account access and consent."
    )
    args = parser.parse_args()
    try:
        server = _create_server(_DIST, allow_login=args.allow_login)
    except OSError as exc:
        parser.exit(1, f"{exc}\n")
    with server, suppress(KeyboardInterrupt):
        print(f"F1 StratLab local chat at http://{_IP}:{_PORT}/chat", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
