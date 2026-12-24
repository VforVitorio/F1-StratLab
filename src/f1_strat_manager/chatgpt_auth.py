"""Local Sign in with ChatGPT account management for F1 StratLab."""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt

from .chatgpt_credentials import (
    Credential,
    CredentialError,
    CredentialStore,
    PendingGrant,
    PendingWriteError,
    Tokens,
    connection_id_for,
)

_ISSUER = "https://auth.openai.com"
_AUTHORIZE = f"{_ISSUER}/api/accounts/authorize"
_TOKEN = f"{_ISSUER}/api/accounts/oauth/token"
_DISCOVERY = f"{_ISSUER}/.well-known/openid-configuration"
_JWKS = f"{_ISSUER}/.well-known/jwks.json"
_RESOURCE = "https://api.openai.com/v1"
_CALLBACK_PATH = "/auth/callback"
_DYNAMIC = "dynamic_agent_client"
_PLAN_SCOPE = "chatgpt.tokens.use.direct"
_SCOPES = f"openid profile email offline_access resource.invoke {_PLAN_SCOPE}"
_CLIENT_ID = re.compile(r"oaiapp_[A-Za-z0-9_-]+")
_BEARER = re.compile(r"[A-Za-z0-9._~+/-]+=*")
_TERMINAL_REFRESH_ERRORS = {
    "invalid_grant",
    "invalid_refresh_token",
    "token_expired",
    "refresh_token_expired",
    "refresh_token_invalidated",
    "refresh_token_reused",
}


class ChatGPTAuthError(RuntimeError):
    """A redacted authentication failure."""


class ChatGPTConsentDenied(ChatGPTAuthError):
    """The issuer reported that the user declined consent."""


class ChatGPTManualDisconnectRequired(CredentialError):
    """An unsaved ChatGPT grant could not be revoked automatically."""


class _IssuerError(ChatGPTAuthError):
    def __init__(self, *, code: str | None = None, retryable: bool = False):
        super().__init__("The OpenAI authorization request failed.")
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class Connection:
    """An opaque local ID and its plan authorization state."""

    connection_id: str
    authorized: bool


def _connection_id(client_id: str) -> str:
    return connection_id_for(_ISSUER, client_id)


def _same_value(received: str, expected: str) -> bool:
    return secrets.compare_digest(received.encode(), expected.encode())


class _Callback:
    """Accept at most one matching browser response on an ephemeral IPv4 port."""

    def __init__(self, state: str):
        self._state = state
        self.result: Queue[dict[str, str]] = Queue(1)
        self._consumed = False
        self._lock = threading.Lock()

        callback = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                self.request.settimeout(3)
                super().setup()

            def log_message(self, *_args):
                # The request line contains the authorization code and state.
                return

            def do_GET(self):
                params = callback.parse(self.path, self.headers.get_all("Host"))
                with callback._lock:
                    if params is None:
                        status = 400
                    elif callback._consumed:
                        status = 409
                    else:
                        callback._consumed = True
                        callback.result.put_nowait(params)
                        status = 200
                body = b"Return to F1 StratLab for the sign-in result."
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.uri = f"http://{self.host}{_CALLBACK_PATH}"

    def parse(self, target: str, hosts: list[str] | None) -> dict[str, str] | None:
        if hosts != [self.host] or not target.startswith(f"{_CALLBACK_PATH}?"):
            return None
        try:
            url = urlsplit(target)
            query = parse_qs(
                url.query,
                keep_blank_values=True,
                strict_parsing=True,
                errors="strict",
                max_num_fields=16,
            )
        except ValueError:
            return None
        if url.fragment or any(len(values) != 1 for values in query.values()):
            return None
        params = {name: values[0] for name, values in query.items()}
        if not _same_value(params.get("state", ""), self._state):
            return None
        if params.get("iss", _ISSUER) != _ISSUER:
            return None
        if ("error" in params) == ("code" in params):
            return None
        if not (params.get("error") or params.get("code")):
            return None
        return params

    def wait(self, open_browser: Callable[[], bool], timeout: float) -> dict[str, str]:
        with self.server:
            thread = threading.Thread(
                target=self.server.serve_forever, kwargs={"poll_interval": 0.02}
            )
            thread.start()
            try:
                if not open_browser():
                    raise ChatGPTAuthError("Could not open the sign-in browser.")
                return self.result.get(timeout=timeout)
            except Empty:
                raise ChatGPTAuthError("ChatGPT sign-in timed out.") from None
            except (OSError, webbrowser.Error):
                raise ChatGPTAuthError("Could not open the sign-in browser.") from None
            finally:
                self.server.shutdown()
                thread.join()


class ChatGPTAuth:
    """Manage OpenAI registrations and sessions for one local installation."""

    def __init__(
        self,
        *,
        directory: Path | None = None,
        transport: httpx.MockTransport | None = None,
        open_browser: Callable[[str], bool] | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        callback_timeout: float = 600,
    ):
        self._store = CredentialStore(directory)
        self._transport = transport
        self._open_browser = open_browser or webbrowser.open
        self._clock = clock
        self._sleep = sleep
        self._callback_timeout = callback_timeout

    def connections(self) -> list[Connection]:
        """List saved registrations without exposing identity claims or tokens."""
        connections = []
        for connection_id in self._store.ids():
            with self._store.locked(connection_id):
                value = self._read(connection_id)
                tokens = value.tokens
                authorized = bool(
                    tokens
                    and value.pending_grant is None
                    and not tokens.identity_pending
                    and _PLAN_SCOPE in tokens.scopes
                    and (tokens.expires_at > self._clock() or tokens.refresh_token)
                )
                connections.append(Connection(connection_id, authorized))
        return connections

    def _read(self, connection_id: str) -> Credential:
        value = self._store.read(connection_id)
        if value is None:
            raise ChatGPTAuthError("Unknown ChatGPT connection.")
        if (
            value.issuer != _ISSUER
            or not _CLIENT_ID.fullmatch(value.client_id)
            or _connection_id(value.client_id) != connection_id
            or value.host_id != self._store.host_id()
        ):
            raise CredentialError("The saved ChatGPT registration does not match this host.")
        return value

    def connect(
        self, connection_id: str | None = None, *, force_consent: bool = False
    ) -> Connection:
        """Register, reauthorize, or resume verification of a saved grant."""
        host_id = self._store.host_id()
        previous = None
        if connection_id is not None:
            with self._store.locked(connection_id):
                previous = self._read(connection_id)
                if previous.pending_grant is not None and not force_consent:
                    return self._confirm_grant(connection_id, previous, previous.pending_grant)
                if previous.revocation_token is not None:
                    previous = self._finish_revocation(connection_id, previous)
        client_id = previous.client_id if previous else _DYNAMIC
        consent = force_consent or bool(
            previous and previous.tokens and _PLAN_SCOPE not in previous.tokens.scopes
        )
        for attempt in range(2):
            code, client_id, verifier, nonce, redirect_uri = self._authorize(
                client_id, host_id, consent=consent
            )
            target = _connection_id(client_id)
            with self._store.locked(target):
                if self._store.read(target) != previous:
                    raise ChatGPTAuthError("The ChatGPT registration changed. Start sign-in again.")
                try:
                    data = self._json(
                        "POST",
                        _TOKEN,
                        {
                            "grant_type": "authorization_code",
                            "code": code,
                            "client_id": client_id,
                            "code_verifier": verifier,
                            "redirect_uri": redirect_uri,
                            "resource": _RESOURCE,
                        },
                    )
                except _IssuerError as exc:
                    if exc.code != "invalid_grant" or attempt:
                        raise
                    continue
                grant = PendingGrant.from_exchange(nonce, self._clock(), data)
                registration = previous or Credential(_ISSUER, client_id, None, host_id)
                backlog = registration.revocation_backlog
                superseded = registration.pending_grant
                if superseded is not None:
                    # Preserve revocation without promoting the superseded grant to a session.
                    refresh = superseded.refresh_token
                    if refresh and refresh not in backlog:
                        backlog += (refresh,)
                pending = replace(registration, pending_grant=grant, revocation_backlog=backlog)
                self._save_pending_grant(target, pending, grant)
                return self._confirm_grant(target, pending, grant)
        raise AssertionError("Authorization must succeed or raise.")

    def _save_pending_grant(
        self, connection_id: str, pending: Credential, grant: PendingGrant
    ) -> None:
        # Keep the exchange in memory while retrying the atomic write under the connection lock.
        staged = False
        for _ in range(2):
            try:
                self._store.write(connection_id, pending)
            except PendingWriteError:
                staged = True
            except (OSError, CredentialError):
                pass
            else:
                return

        if staged:
            raise CredentialError("Could not confirm durable storage of the pending ChatGPT grant.")
        saved = None
        with suppress(OSError, CredentialError):
            saved = self._store.read(connection_id)
        if saved == pending:
            # Replacement can succeed before a directory sync fails. Leave the visible grant pending.
            raise CredentialError("Could not confirm durable storage of the pending ChatGPT grant.")

        refresh = grant.refresh_token
        if refresh is None:
            raise CredentialError(
                "Could not save the pending ChatGPT grant. No refresh token was issued."
            )
        previous_refresh = pending.tokens.refresh_token if pending.tokens else None
        if refresh == previous_refresh or refresh in pending.revocation_backlog:
            raise CredentialError(
                "Could not save the pending ChatGPT grant. Its refresh token is already saved."
            )
        try:
            self._revoke(pending.client_id, refresh)
        except ChatGPTAuthError:
            raise ChatGPTManualDisconnectRequired(
                "Could not save the pending ChatGPT grant. Remote revocation was not confirmed. "
                "Disconnect the app in ChatGPT Settings."
            ) from None
        raise CredentialError(
            "Could not save the pending ChatGPT grant. The unsaved ChatGPT grant was revoked."
        )

    def _confirm_grant(
        self, connection_id: str, value: Credential, grant: PendingGrant
    ) -> Connection:
        identity = self._identity(
            grant.response.get("id_token"), value.client_id, grant.nonce, initial=True
        )
        if value.subject is not None and identity != value.subject:
            raise ChatGPTAuthError("The signed-in ChatGPT account does not match.")
        tokens = self._tokens(grant.response, nonce=grant.nonce, received_at=grant.received_at)
        previous_refresh = value.tokens.refresh_token if value.tokens else None
        # A new authorization can issue a separate grant. Keep superseded tokens revocable.
        backlog = tuple(
            token
            for token in dict.fromkeys((*value.revocation_backlog, previous_refresh))
            if token and token != tokens.refresh_token
        )
        self._store.write(
            connection_id,
            replace(
                value,
                subject=identity,
                tokens=tokens,
                pending_grant=None,
                revocation_backlog=backlog,
            ),
        )
        return Connection(connection_id, _PLAN_SCOPE in tokens.scopes)

    def _authorize(self, client_id: str, host_id: str, *, consent: bool):
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        try:
            callback = _Callback(state)
        except OSError:
            raise ChatGPTAuthError("Could not start the local sign-in callback.") from None
        params = {
            "client_id": client_id,
            "ext_agent_host_id": host_id,
            "response_type": "code",
            "redirect_uri": callback.uri,
            "scope": _SCOPES,
            "resource": _RESOURCE,
            "state": state,
            "nonce": nonce,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        }
        if client_id == _DYNAMIC:
            params["agent_name_hint"] = "F1 StratLab"
        if consent:
            params["prompt"] = "consent"
        # Retained identity tokens stay local. The system browser can pass URLs
        # through process arguments, so use OpenAI's account selector on return.
        url = f"{_AUTHORIZE}?{urlencode(params)}"
        result = callback.wait(lambda: self._open_browser(url), self._callback_timeout)
        if "error" in result:
            if result["error"] == "access_denied":
                raise ChatGPTConsentDenied("ChatGPT consent was denied.")
            raise ChatGPTAuthError("OpenAI did not authorize the ChatGPT connection.")
        issued = result.get("client_id", client_id)
        if not _CLIENT_ID.fullmatch(issued) or (client_id != _DYNAMIC and issued != client_id):
            raise ChatGPTAuthError("The callback did not return the expected OpenAI client ID.")
        return result["code"], issued, verifier, nonce, callback.uri

    def _request(self, method: str, url: str, data: dict[str, str] | None = None) -> httpx.Response:
        with httpx.Client(
            transport=self._transport, trust_env=False, timeout=10.0, follow_redirects=False
        ) as client:
            try:
                return client.request(method, url, data=data)
            except httpx.RequestError:
                raise _IssuerError(retryable=True) from None

    def _json(self, method: str, url: str, form: dict[str, str] | None = None) -> dict:
        response = self._request(method, url, form)
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code != 200:
            error = body.get("error") if isinstance(body, dict) else None
            known = _TERMINAL_REFRESH_ERRORS | {"invalid_client"}
            code = (
                error
                if 400 <= response.status_code < 500 and isinstance(error, str) and error in known
                else None
            )
            raise _IssuerError(code=code, retryable=response.status_code >= 500)
        if not isinstance(body, dict):
            raise ChatGPTAuthError("OpenAI returned an invalid authorization response.")
        return body

    def _identity(self, token: object, client_id: str, nonce: str, *, initial: bool) -> str:
        try:
            if not isinstance(token, str):
                raise ValueError
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
                raise ValueError
            keys = self._json("GET", _JWKS).get("keys")
            if not isinstance(keys, list):
                raise ValueError
            matched = [key for key in keys if isinstance(key, dict) and key.get("kid") == kid]
            if len(matched) != 1:
                raise ValueError
            key = matched[0]
            if (
                key.get("kty") != "RSA"
                or key.get("alg", "RS256") != "RS256"
                or key.get("use", "sig") != "sig"
            ):
                raise ValueError
            signing_key = jwt.PyJWK.from_dict(key, algorithm="RS256").key
            retried = False
            while True:
                try:
                    claims = jwt.decode(
                        token,
                        signing_key,
                        algorithms=["RS256"],
                        issuer=_ISSUER,
                        audience=client_id,
                        options={"require": ["iss", "aud", "sub", "exp", "iat"]},
                    )
                except jwt.ImmatureSignatureError:
                    if retried:
                        raise
                    # Let a small issuer clock lead elapse before checking again.
                    self._sleep(0.5)
                    retried = True
                else:
                    break
            audience = claims["aud"]
            if ("azp" in claims or isinstance(audience, list) and len(audience) > 1) and claims.get(
                "azp"
            ) != client_id:
                raise ValueError
            if initial or "nonce" in claims:
                actual_nonce = claims.get("nonce")
                if not isinstance(actual_nonce, str) or not _same_value(actual_nonce, nonce):
                    raise ValueError
            subject = claims["sub"]
            if not isinstance(subject, str) or not subject.strip():
                raise ValueError
            return subject
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
            raise ChatGPTAuthError("OpenAI returned an invalid identity token.") from None

    def _tokens(
        self,
        data: dict,
        *,
        nonce: str,
        previous: Tokens | None = None,
        received_at: float | None = None,
    ) -> Tokens:
        access = data.get("access_token")
        refresh = data.get("refresh_token")
        identity = data.get("id_token", previous.id_token if previous else None)
        expiry = data.get("expires_in")
        scope = data.get("scope", "")
        kind = data.get("token_type")
        if (
            not isinstance(access, str)
            or not _BEARER.fullmatch(access)
            or not isinstance(identity, str)
            or not identity
            or type(expiry) is not int
            or not 0 < expiry <= 86400
            or not isinstance(scope, str)
            or not isinstance(kind, str)
            or kind.lower() != "bearer"
            or refresh is not None
            and (not isinstance(refresh, str) or not refresh)
        ):
            raise ChatGPTAuthError("OpenAI returned invalid ChatGPT session credentials.")
        scopes = tuple(scope.split())
        if (previous or _PLAN_SCOPE in scopes) and not refresh:
            raise ChatGPTAuthError("OpenAI did not return a renewable ChatGPT session.")
        if previous and refresh == previous.refresh_token:
            raise ChatGPTAuthError("OpenAI did not rotate the ChatGPT refresh token.")
        issued_at = self._clock() if received_at is None else received_at
        return Tokens(access, refresh, identity, nonce, issued_at + expiry, scopes)

    def auth_for(self, connection_id: str) -> PlanAuth:
        """Return origin-bound HTTPX authentication with a redirect-free client."""
        return PlanAuth(lambda: self._access_token(connection_id))

    @contextmanager
    def _access_token(self, connection_id: str) -> Iterator[str]:
        with self._store.locked(connection_id):
            value = self._read(connection_id)
            tokens = value.tokens
            if value.pending_grant is not None or not tokens or _PLAN_SCOPE not in tokens.scopes:
                raise ChatGPTAuthError("ChatGPT plan usage is not authorized for this connection.")
            if tokens.identity_pending:
                tokens = self._confirm_refresh_identity(connection_id, value, tokens)
            if tokens.expires_at <= self._clock() + 60:
                tokens = self._refresh(connection_id, value, tokens)
            if (
                _PLAN_SCOPE not in tokens.scopes
                or tokens.expires_at <= self._clock()
                or not _BEARER.fullmatch(tokens.access_token)
            ):
                raise ChatGPTAuthError("ChatGPT plan usage is not authorized for this connection.")
            yield tokens.access_token

    def _refresh(self, connection_id: str, value: Credential, tokens: Tokens) -> Tokens:
        if not tokens.refresh_token:
            raise ChatGPTAuthError("Sign in again to renew this ChatGPT connection.")
        try:
            data = self._json(
                "POST",
                _TOKEN,
                {
                    "grant_type": "refresh_token",
                    "client_id": value.client_id,
                    "refresh_token": tokens.refresh_token,
                    "resource": _RESOURCE,
                },
            )
        except _IssuerError as exc:
            if exc.code in _TERMINAL_REFRESH_ERRORS:
                self._store.write(connection_id, replace(value, tokens=None))
                raise ChatGPTAuthError(
                    "The ChatGPT session expired or was revoked. Sign in again."
                ) from None
            raise
        try:
            rotated = self._tokens(data, nonce=tokens.nonce, previous=tokens)
        except ChatGPTAuthError:
            refresh = data.get("refresh_token")
            # Keep a rotated credential revocable even if the rest of the response is invalid.
            revocation_token = (
                refresh if isinstance(refresh, str) and refresh else tokens.refresh_token
            )
            replacement = replace(value, tokens=None, revocation_token=revocation_token)
            self._persist_refresh_credential(connection_id, value, replacement, revocation_token)
            raise
        # Rotation can invalidate the old token immediately. Save the replacement
        # before fetching JWKS and keep it unusable until that check succeeds.
        rotated = replace(rotated, identity_pending="id_token" in data)
        replacement = replace(value, tokens=rotated, revocation_token=None)
        self._persist_refresh_credential(connection_id, value, replacement, rotated.refresh_token)
        if rotated.identity_pending:
            return self._confirm_refresh_identity(connection_id, value, rotated)
        return rotated

    def _persist_refresh_credential(
        self,
        connection_id: str,
        previous: Credential,
        replacement: Credential,
        compensating_refresh: str | None,
    ) -> None:
        staged_pending = False
        for _ in range(2):
            try:
                self._store.write(connection_id, replacement)
            except (OSError, CredentialError) as error:
                staged_pending = staged_pending or isinstance(error, PendingWriteError)
                try:
                    if self._store.read(connection_id) == replacement:
                        return
                except (OSError, CredentialError) as read_error:
                    staged_pending = staged_pending or isinstance(read_error, PendingWriteError)
            else:
                return

        if staged_pending:
            raise PendingWriteError(
                "Could not promote the staged private ChatGPT credential. "
                "It remains available for recovery."
            )
        if compensating_refresh:
            try:
                self._revoke(previous.client_id, compensating_refresh)
            except ChatGPTAuthError:
                raise CredentialError(
                    "Could not save refresh recovery state. Remote revocation was not confirmed. "
                    "Disconnect the app in ChatGPT Settings."
                ) from None
        raise CredentialError(
            "Could not save refresh recovery state. The rotated ChatGPT token was revoked."
        )

    def _confirm_refresh_identity(
        self, connection_id: str, value: Credential, tokens: Tokens
    ) -> Tokens:
        if self._identity(tokens.id_token, value.client_id, tokens.nonce, initial=False) != (
            value.subject
        ):
            raise ChatGPTAuthError("The renewed ChatGPT identity does not match.")
        verified = replace(tokens, identity_pending=False)
        self._store.write(connection_id, replace(value, tokens=verified))
        return verified

    def sign_out(self, connection_id: str) -> None:
        """Disable local access and resume revocation until each token is confirmed."""
        with self._store.locked(connection_id):
            value = self._read(connection_id)
            refresh = value.tokens.refresh_token if value.tokens else None
            pending_refresh = value.pending_grant.refresh_token if value.pending_grant else None
            pending = tuple(
                token
                for token in dict.fromkeys(
                    (value.revocation_token, refresh, pending_refresh, *value.revocation_backlog)
                )
                if token
            )
            revoking = replace(
                value,
                tokens=None,
                pending_grant=None,
                revocation_token=pending[0] if pending else None,
                revocation_backlog=pending[1:],
            )
            if revoking != value:
                try:
                    self._store.write(connection_id, revoking)
                except (OSError, CredentialError):
                    raise CredentialError("Could not clear the local ChatGPT session.") from None
            self._finish_revocation(connection_id, revoking)

    def _finish_revocation(self, connection_id: str, value: Credential) -> Credential:
        while value.revocation_token is not None:
            self._revoke(value.client_id, value.revocation_token)
            backlog = value.revocation_backlog
            value = replace(
                value,
                revocation_token=backlog[0] if backlog else None,
                revocation_backlog=backlog[1:],
            )
            self._store.write(connection_id, value)
        return value

    def _revoke(self, client_id: str, refresh_token: str) -> None:
        for attempt in range(3):
            try:
                discovery = self._json("GET", _DISCOVERY)
                endpoint = discovery.get("revocation_endpoint")
                if discovery.get("issuer") != _ISSUER or not isinstance(endpoint, str):
                    break
                url = httpx.URL(endpoint)
                if (
                    url.scheme != "https"
                    or url.host != "auth.openai.com"
                    or url.port is not None
                    or url.userinfo
                    or url.fragment
                    or url.query
                    or not url.path.startswith("/")
                ):
                    break
                response = self._request(
                    "POST",
                    str(url),
                    {
                        "token": refresh_token,
                        "token_type_hint": "refresh_token",
                        "client_id": client_id,
                    },
                )
                if response.status_code == 200:
                    return
                if response.status_code < 500:
                    break
            except _IssuerError as exc:
                if not exc.retryable:
                    break
            except (httpx.InvalidURL, ChatGPTAuthError):
                break
            if attempt < 2:
                self._sleep(0.25 * 2**attempt)
        raise ChatGPTAuthError(
            "Local ChatGPT access was disabled. Remote revocation was not confirmed. "
            "Retry sign-out or disconnect the app in ChatGPT Settings."
        )


def _check_plan_endpoint(request: httpx.Request) -> None:
    if (
        request.url.scheme != "https"
        or request.url.host != "api.openai.com"
        or request.url.port is not None
        or request.url.userinfo
        or request.url.fragment
        or request.headers.get_list("host") != ["api.openai.com"]
        or (request.method, request.url.raw_path)
        not in {("GET", b"/v1/models"), ("POST", b"/v1/responses")}
    ):
        raise ChatGPTAuthError("This request is outside the ChatGPT plan endpoints.")


class PlanAuth(httpx.Auth):
    """Attach the selected session's bearer only through the guarded HTTPX client."""

    def __init__(self, token: Callable[[], str | AbstractContextManager[str]]):
        self._token = token
        self._request_guard = object()

    def client(
        self, *, transport: httpx.MockTransport | None = None, timeout: float = 30.0
    ) -> httpx.Client:
        """Open an HTTPX client for the selected connection and fixed OpenAI origin."""
        return _PlanClient(self, transport=transport, timeout=timeout)

    def sync_auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        if request.extensions.pop("f1_stratlab_plan_guard", None) is not self._request_guard:
            raise ChatGPTAuthError("Use the ChatGPT plan authentication object's client().")
        _check_plan_endpoint(request)
        request.headers.pop("Authorization", None)
        response = yield request
        if response.is_redirect:
            raise ChatGPTAuthError("OpenAI returned an unexpected redirect.")

    async def async_auth_flow(self, request: httpx.Request):
        raise ChatGPTAuthError("Use the synchronous ChatGPT plan client.")
        yield request  # Keep the HTTPX async generator interface.


class _PlanTransport(httpx.BaseTransport):
    def __init__(
        self,
        mock: httpx.MockTransport | None,
        token: Callable[[], str | AbstractContextManager[str]],
    ):
        if mock is not None and type(mock) is not httpx.MockTransport:
            raise ChatGPTAuthError("Only the built-in ChatGPT plan transport or a mock is allowed.")
        self._transport = mock if mock is not None else httpx.HTTPTransport(trust_env=False)
        self._token = token

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        # HTTPX request hooks run after auth. Check the URL again at the boundary.
        _check_plan_endpoint(request)
        # HTTPcore trace callbacks receive live connect and TLS arguments.
        request.extensions = {
            name: value for name, value in request.extensions.items() if name == "timeout"
        }
        # Take the session lock after hooks and hold it through dispatch, before logout can proceed.
        token = self._token()
        with nullcontext(token) if isinstance(token, str) else token as bearer:
            request.headers["Authorization"] = f"Bearer {bearer}"
            try:
                return self._transport.handle_request(request)
            finally:
                request.headers.pop("Authorization", None)

    def close(self) -> None:
        self._transport.close()


class _PlanClient(httpx.Client):
    def __init__(self, auth: PlanAuth, *, transport: httpx.MockTransport | None, timeout: float):
        self._plan_auth = auth
        super().__init__(
            auth=auth,
            base_url="https://api.openai.com",
            transport=_PlanTransport(transport, auth._token),
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
            event_hooks={"response": [self._reject_redirect]},
        )

    @staticmethod
    def _reject_redirect(response: httpx.Response) -> None:
        if response.is_redirect:
            raise ChatGPTAuthError("OpenAI returned an unexpected redirect.")

    def send(
        self,
        request: httpx.Request,
        *,
        stream=False,
        auth=httpx.USE_CLIENT_DEFAULT,
        follow_redirects=httpx.USE_CLIENT_DEFAULT,
    ) -> httpx.Response:
        request.extensions["f1_stratlab_plan_guard"] = self._plan_auth._request_guard
        return super().send(request, stream=stream, auth=self._plan_auth, follow_redirects=False)


def connections() -> list[Connection]:
    """List saved ChatGPT connection IDs and plan authorization states."""
    return ChatGPTAuth().connections()


def connect(connection_id: str | None = None) -> Connection:
    """Authorize a ChatGPT connection using the system browser."""
    return ChatGPTAuth().connect(connection_id)


def auth_for(connection_id: str) -> PlanAuth:
    """Return HTTPX authentication and a locked-down client for a connection."""
    return ChatGPTAuth().auth_for(connection_id)


def sign_out(connection_id: str) -> None:
    """Revoke and clear the selected ChatGPT session."""
    ChatGPTAuth().sign_out(connection_id)
