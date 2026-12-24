"""Offline exercises of the real OAuth, HTTPX and credential paths."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpcore
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from filelock import FileLock, Timeout

from src.f1_strat_manager.chatgpt_auth import (
    ChatGPTAuth,
    ChatGPTAuthError,
    ChatGPTConsentDenied,
    ChatGPTManualDisconnectRequired,
)
from src.f1_strat_manager.chatgpt_credentials import CredentialError, CredentialStore

ISSUER = "https://auth.openai.com"
DIRECT = "chatgpt.tokens.use.direct"
CLIENT_ID = "oaiapp_fixture"
DISCOVERY = "/.well-known/openid-configuration"
JWKS = "/.well-known/jwks.json"
REVOKE = "/api/accounts/oauth/revoke"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex

    def loopback_only(method):
        def guarded(sock, address):
            assert isinstance(address, tuple) and address[0] == "127.0.0.1"
            return method(sock, address)

        return guarded

    monkeypatch.setattr(socket.socket, "connect", loopback_only(connect))
    monkeypatch.setattr(socket.socket, "connect_ex", loopback_only(connect_ex))
    getaddrinfo = socket.getaddrinfo

    def loopback_lookup(host, *args, **kwargs):
        assert host == "127.0.0.1"
        return getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", loopback_lookup)

    def unexpected_browser(*args, **kwargs):
        pytest.fail("A real browser must not be opened")

    monkeypatch.setattr("webbrowser.open", unexpected_browser)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-offline-decoy")


@pytest.fixture(scope="module")
def signing_keys():
    return tuple(rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


class Issuer:
    def __init__(self, directory, signing_keys):
        self.directory = directory
        self.key, self.other_key = signing_keys
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        self.jwks = {"keys": [{**public, "kid": "fixture-key", "alg": "RS256", "use": "sig"}]}
        self.jwks_action = lambda _request: None
        self.claims = {}
        self.token_claims = {}
        self.bad_signature = False
        self.auths = []
        self.calls = []
        self.callback_action = lambda _params: None
        self.callback_status = 200
        self.granted_scope = f"openid offline_access {DIRECT}"
        self.token_status = 200
        self.token_error = "invalid_grant"
        self.refresh_action = lambda: None
        self.revoke_action = lambda: None
        self.revoke_status = 200
        self.revocation_endpoint = f"{ISSUER}/api/accounts/oauth/revoke"
        self.expected_refresh = "refresh-fixture-0"
        self.exchange_tokens = ("access-fixture-0", "refresh-fixture-0")
        self.sleeps = []
        self.time = 10_000

    def manager(self):
        return ChatGPTAuth(
            directory=self.directory,
            transport=httpx.MockTransport(self.request),
            open_browser=self.browser,
            clock=lambda: self.time,
            sleep=self.sleeps.append,
            callback_timeout=0.1,
        )

    def browser(self, url):
        parsed = urlsplit(url)
        assert f"{parsed.scheme}://{parsed.netloc}" == ISSUER
        assert parsed.path == "/api/accounts/authorize"
        params = {name: values[0] for name, values in parse_qs(parsed.query).items()}
        assert DIRECT in params["scope"].split()
        assert params["resource"] == "https://api.openai.com/v1"
        assert "id_token_hint" not in params
        self.auths.append(params)
        reply = {
            "code": "code-fixture",
            "state": params["state"],
            "scope": DIRECT,
        }
        if params["client_id"] == "dynamic_agent_client":
            assert params["agent_name_hint"] == "F1 StratLab"
            reply["client_id"] = CLIENT_ID
        else:
            assert params["client_id"] == CLIENT_ID
            assert "agent_name_hint" not in params
        override = self.callback_action(reply)
        if override is not False:
            assert self.callback(reply) == self.callback_status
        return True

    def callback(self, params, *, host=None):
        redirect = urlsplit(self.auths[-1]["redirect_uri"])
        assert redirect.hostname == "127.0.0.1"
        assert redirect.path == "/auth/callback"
        with closing(
            http.client.HTTPConnection(redirect.hostname, redirect.port, timeout=1)
        ) as client:
            target = f"{redirect.path}?{urlencode(params, doseq=True)}"
            client.request("GET", target, headers={} if host is None else {"Host": host})
            response = client.getresponse()
            assert response.headers["Cache-Control"] == "no-store"
            assert b"code-fixture" not in response.read()
            return response.status

    def request(self, request):
        assert request.url.host == "auth.openai.com"
        assert request.url.scheme == "https"
        assert "Authorization" not in request.headers
        form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
        self.calls.append((request.url.path, form))
        if request.url.path == "/.well-known/jwks.json":
            return self.jwks_action(request) or httpx.Response(200, json=self.jwks)
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200, json={"issuer": ISSUER, "revocation_endpoint": self.revocation_endpoint}
            )
        assert request.method == "POST"
        assert form["client_id"] == CLIENT_ID
        if request.url.path == "/api/accounts/oauth/revoke":
            assert form == {
                "token": self.expected_refresh,
                "token_type_hint": "refresh_token",
                "client_id": CLIENT_ID,
            }
            self.revoke_action()
            return httpx.Response(self.revoke_status)
        assert request.url.path == "/api/accounts/oauth/token"
        assert form["resource"] == "https://api.openai.com/v1"
        assert "client_secret" not in form
        if form["grant_type"] == "refresh_token":
            assert form["refresh_token"] == self.expected_refresh
            assert "scope" not in form
            self.refresh_action()
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": self.token_error})
            self.expected_refresh = "refresh-fixture-rotated"
            return httpx.Response(
                200,
                json={
                    "access_token": "access-fixture-rotated",
                    "refresh_token": self.expected_refresh,
                    "expires_in": 3600,
                    "scope": self.granted_scope,
                    "token_type": "Bearer",
                    **self.token_claims,
                },
            )
        assert form["grant_type"] == "authorization_code"
        assert form["code"] == "code-fixture"
        auth = self.auths[-1]
        assert form["redirect_uri"] == auth["redirect_uri"]
        assert auth["code_challenge_method"] == "S256"
        challenge = hashlib.sha256(form["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(challenge).rstrip(b"=").decode() == auth["code_challenge"]
        access, self.expected_refresh = self.exchange_tokens
        if self.token_status != 200:
            return httpx.Response(
                self.token_status,
                headers={"Location": "https://external.invalid/token"},
                json={"error": self.token_error, "error_description": "private-fixture-error"},
            )
        return httpx.Response(
            200,
            json={
                "id_token": self.identity_token(),
                "access_token": access,
                "refresh_token": self.expected_refresh,
                "expires_in": 3600,
                "scope": self.granted_scope,
                "token_type": "Bearer",
                **self.token_claims,
            },
        )

    def identity_token(self):
        now = int(time.time())
        return jwt.encode(
            {
                "iss": ISSUER,
                "sub": "private-fixture-subject",
                "aud": CLIENT_ID,
                "nonce": self.auths[-1]["nonce"],
                "iat": now - 1,
                "exp": now + 60,
                **self.claims,
            },
            self.other_key if self.bad_signature else self.key,
            algorithm="RS256",
            headers={"kid": "fixture-key"},
        )


@pytest.fixture
def issuer(tmp_path, signing_keys):
    return Issuer(tmp_path / "chatgpt", signing_keys)


def model_bearer(manager, connection):
    def model(request):
        assert str(request.url) == "https://api.openai.com/v1/models"
        return httpx.Response(200, text=request.headers["Authorization"])

    with manager.auth_for(connection.connection_id).client(
        transport=httpx.MockTransport(model)
    ) as client:
        return client.get("/v1/models").text


def auth_process(
    issuer, connection_id, action, *, interrupt=None, unconfirmed=None, offline_jwks=False
):
    script = """
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from src.f1_strat_manager.chatgpt_auth import ChatGPTAuth, ChatGPTAuthError

def request(request):
    assert str(request.url).startswith('https://auth.openai.com/')
    path = request.url.path
    if path == interrupt:
        os._exit(73)
    calls.append((path, parse_qs(request.content.decode())))
    if path == '/.well-known/jwks.json':
        if offline_jwks:
            return httpx.Response(503)
        return httpx.Response(200, json=jwks)
    if path == '/.well-known/openid-configuration':
        return httpx.Response(200, json=discovery)
    assert path == '/api/accounts/oauth/revoke'
    return httpx.Response(503 if calls[-1][1]['token'] == [unconfirmed] else 200)

def unexpected_request(*args):
    raise AssertionError('unexpected browser or model request')

def block_network(event, args):
    assert event not in {'socket.connect', 'socket.getaddrinfo'}

directory, connection_id, action, clock, jwks, discovery, interrupt, unconfirmed, offline_jwks = json.load(sys.stdin)
sys.addaudithook(block_network)
calls = []
manager = ChatGPTAuth(directory=Path(directory), transport=httpx.MockTransport(request),
                     open_browser=unexpected_request, clock=lambda: clock, sleep=lambda _: None)
error = None
before = manager.connections()[0].authorized
try:
    if action == 'verify':
        manager.connect(connection_id)
    elif action == 'model':
        with manager.auth_for(connection_id).client(
            transport=httpx.MockTransport(unexpected_request)
        ) as client:
            client.get('/v1/models')
    else:
        assert action == 'revoke'
        manager.sign_out(connection_id)
except ChatGPTAuthError as exc:
    error = str(exc)
print(json.dumps([before, manager.connections()[0].authorized, calls, error]))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        input=json.dumps(
            [
                str(issuer.directory),
                connection_id,
                action,
                issuer.time,
                issuer.jwks,
                {"issuer": ISSUER, "revocation_endpoint": issuer.revocation_endpoint},
                interrupt,
                unconfirmed,
                offline_jwks,
            ]
        ),
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    if interrupt:
        assert result.returncode == 73, result.stderr
        return None
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def crash_after_fsync(issuer, stage, connection_id=None):
    script = """
import json
import os
import runpy
import sys
from pathlib import Path
import httpx
from cryptography.hazmat.primitives.serialization import load_pem_private_key

def loopback_only(event, args):
    if event == 'socket.connect':
        assert args[1][0] == '127.0.0.1'
    if event == 'socket.getaddrinfo':
        assert args[0] == '127.0.0.1'

def exit_after_sync(descriptor):
    sync(descriptor)
    os._exit(73)

def unexpected_model(request):
    raise AssertionError('unverified bearer reached the model')

directory, stage, connection_id, clock, nonce, keys = json.load(sys.stdin)
fixture = runpy.run_path(sys.argv[1])['Issuer']
issuer = fixture(Path(directory), [load_pem_private_key(key.encode(), None) for key in keys])
issuer.time = clock
sys.addaudithook(loopback_only)
sync = os.fsync
os.fsync = exit_after_sync
manager = issuer.manager()
if stage == 'host':
    manager._store.host_id()
elif stage == 'initial':
    manager.connect()
else:
    assert stage == 'rotation'
    issuer.auths.append({'nonce': nonce})
    issuer.token_claims['id_token'] = issuer.identity_token()
    with manager.auth_for(connection_id).client(
        transport=httpx.MockTransport(unexpected_model)
    ) as client:
        client.get('/v1/models')
"""
    keys = [
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode("ascii")
        for key in (issuer.key, issuer.other_key)
    ]
    nonce = issuer.auths[-1]["nonce"] if connection_id else None
    result = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).resolve())],
        input=json.dumps([str(issuer.directory), stage, connection_id, issuer.time, nonce, keys]),
        text=True,
        capture_output=True,
        timeout=12,
        check=False,
    )
    assert result.returncode == 73, result.stderr


@pytest.mark.parametrize("stage", ["initial", "rotation"])
@pytest.mark.parametrize("recovery", ["verify", "revoke"])
def test_process_recovers_credential_fsynced_before_replace(issuer, stage, recovery):
    if stage == "rotation":
        connection = issuer.manager().connect()
        connection_id = connection.connection_id
        issuer.time += 3600
        expected_refresh = "refresh-fixture-rotated"
    else:
        CredentialStore(issuer.directory).host_id()
        connection_id = hashlib.sha256(f"{ISSUER}\n{CLIENT_ID}".encode()).hexdigest()
        expected_refresh = "refresh-fixture-0"
    record_path = issuer.directory / f"{connection_id}.json"
    original = record_path.read_bytes() if record_path.exists() else None

    crash_after_fsync(issuer, stage, connection_id if stage == "rotation" else None)

    assert (record_path.read_bytes() if record_path.exists() else None) == original
    [stage_file] = issuer.directory.glob(f".pending-{connection_id}.json-*")
    candidate = json.loads(stage_file.read_text(encoding="utf-8"))
    pending = candidate["pending_grant"] if stage == "initial" else candidate["tokens"]
    assert pending["identity_pending"] is True

    before, after, calls, error = auth_process(issuer, connection_id, "model", offline_jwks=True)
    assert not before and not after
    if stage == "initial":
        assert not calls and "not authorized" in error
    else:
        assert calls == [[JWKS, {}]] and "request failed" in error
    assert not stage_file.exists()
    assert json.loads(record_path.read_text(encoding="utf-8")) == candidate

    if recovery == "verify":
        [connection] = issuer.manager().connections()
        if stage == "initial":
            assert issuer.manager().connect(connection_id).authorized
        expected_access = "access-fixture-0" if stage == "initial" else "access-fixture-rotated"
        assert model_bearer(issuer.manager(), connection) == f"Bearer {expected_access}"

    before, after, calls, error = auth_process(issuer, connection_id, "revoke")
    assert before == (recovery == "verify") and not after and error is None
    assert calls[-1][1]["token"] == [expected_refresh]


def test_host_id_recovers_private_stage_after_process_exit(issuer):
    crash_after_fsync(issuer, "host")
    [stage_file] = issuer.directory.glob(".pending-host.json-*")
    expected = json.loads(stage_file.read_text(encoding="utf-8"))["host_id"]
    assert not (issuer.directory / "host.json").exists()
    assert CredentialStore(issuer.directory).host_id() == expected
    assert not stage_file.exists()


def test_recovery_selects_latest_complete_stage_and_discards_invalid_candidates(issuer):
    connection = issuer.manager().connect()
    connection_id = connection.connection_id
    target = issuer.directory / f"{connection_id}.json"
    original = json.loads(target.read_text(encoding="utf-8"))
    candidates = {
        "older": {**original, "tokens": None, "revocation_token": "refresh-fixture-older"},
        "latest": {**original, "tokens": None, "revocation_token": "refresh-fixture-latest"},
        "invalid": {**original, "tokens": {"refresh_token": "refresh-fixture-invalid"}},
        "wrong-target": {**original, "client_id": "oaiapp_different"},
    }
    extra_token = json.loads(json.dumps(original))
    extra_token["tokens"]["unexpected"] = "fixture"
    candidates["extra-token-field"] = extra_token
    extra_grant = json.loads(json.dumps(original))
    extra_grant["pending_grant"] = {
        "nonce": "fixture-nonce",
        "received_at": 10,
        "response": {
            "id_token": None,
            "access_token": None,
            "refresh_token": None,
            "expires_in": None,
            "scope": None,
            "token_type": None,
        },
        "identity_pending": True,
        "unexpected": "fixture",
    }
    candidates["extra-pending-field"] = extra_grant
    for order, (label, record) in enumerate(candidates.items(), start=1):
        candidate = issuer.directory / f".pending-{connection_id}.json-{label}"
        candidate.touch(mode=0o600)
        candidate.write_text(json.dumps(record), encoding="utf-8")
        os.utime(candidate, times=(order, order))
    broken = issuer.directory / f".pending-{connection_id}.json-incomplete"
    broken.touch(mode=0o600)
    broken.write_text('{"issuer":', encoding="utf-8")
    target.unlink()

    store = CredentialStore(issuer.directory)
    assert store.ids() == [connection_id]
    assert target.exists()
    assert not issuer.manager().connections()[0].authorized
    assert json.loads(target.read_text(encoding="utf-8")) == candidates["latest"]
    assert not list(issuer.directory.glob(".pending-*"))
    assert not issuer.manager().connections()[0].authorized


def test_recovery_rejects_staged_legacy_tokens_without_identity_pending(issuer):
    connection = issuer.manager().connect()
    connection_id = connection.connection_id
    target = issuer.directory / f"{connection_id}.json"
    original = target.read_bytes()
    candidate = json.loads(original)
    del candidate["tokens"]["identity_pending"]
    staged = issuer.directory / f".pending-{connection_id}.json-old-schema"
    staged.write_text(json.dumps(candidate), encoding="utf-8")
    os.chmod(staged, 0o600)

    with issuer.manager()._store.locked(connection_id):
        saved = issuer.manager()._store.read(connection_id)

    assert saved == issuer.manager()._read(connection_id)
    assert target.read_bytes() == original
    assert not staged.exists()


def test_recovery_rejects_staged_credential_for_another_host(issuer):
    connection = issuer.manager().connect()
    connection_id = connection.connection_id
    target = issuer.directory / f"{connection_id}.json"
    original = target.read_bytes()
    candidate = json.loads(original)
    candidate["host_id"] = f"urn:uuid:{uuid.uuid4()}"
    staged = issuer.directory / f".pending-{connection_id}.json-other-host"
    staged.write_text(json.dumps(candidate), encoding="utf-8")
    os.chmod(staged, 0o600)

    with issuer.manager()._store.locked(connection_id):
        saved = issuer.manager()._store.read(connection_id)

    assert saved == issuer.manager()._read(connection_id)
    assert target.read_bytes() == original
    assert not staged.exists()


def test_recovery_rejects_initial_pending_grant_for_another_host(issuer):
    manager = issuer.manager()
    issuer.jwks_action = lambda _request: httpx.Response(503)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        manager.connect()
    [connection] = manager.connections()
    connection_id = connection.connection_id
    target = issuer.directory / f"{connection_id}.json"
    candidate = json.loads(target.read_text(encoding="utf-8"))
    candidate["host_id"] = f"urn:uuid:{uuid.uuid4()}"
    target.unlink()
    staged = issuer.directory / f".pending-{connection_id}.json-initial-other-host"
    staged.write_text(json.dumps(candidate), encoding="utf-8")
    os.chmod(staged, 0o600)

    assert issuer.manager().connections() == []
    assert not target.exists()
    assert not staged.exists()


def test_recovery_checks_permissions_before_parsing_or_removing_a_candidate(issuer):
    connection = issuer.manager().connect()
    source = issuer.directory / "linked-fixture"
    source.touch(mode=0o600)
    source.write_text("invalid JSON", encoding="utf-8")
    candidate = issuer.directory / f".pending-{connection.connection_id}.json-linked"
    os.link(source, candidate)

    with pytest.raises(CredentialError, match="regular private files"):
        issuer.manager().connections()
    assert candidate.exists()


@pytest.mark.parametrize("jwks_failure", ["503", "timeout"])
@pytest.mark.parametrize("action", ["verify", "revoke", "verify_without_scope"])
def test_initial_grant_survives_jwks_failure_and_process_restart(issuer, jwks_failure, action):
    def fail_jwks(request):
        [path] = set(issuer.directory.glob("*.json")) - {issuer.directory / "host.json"}
        record = json.loads(path.read_text(encoding="utf-8"))
        pending = record["pending_grant"]
        assert record["tokens"] is None and record["subject"] is None
        assert pending["identity_pending"] is True
        assert pending["nonce"] == issuer.auths[-1]["nonce"]
        assert pending["response"]["refresh_token"] == "refresh-fixture-0"
        assert pending["response"]["id_token"]
        if jwks_failure == "503":
            return httpx.Response(503)
        raise httpx.ReadTimeout("offline fixture", request=request)

    if action == "verify_without_scope":
        issuer.granted_scope = "openid offline_access"
    issuer.jwks_action = fail_jwks
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        issuer.manager().connect()
    [connection] = issuer.manager().connections()
    before, after, calls, error = auth_process(issuer, connection.connection_id, "model")
    assert not before and not after and not calls and "not authorized" in error
    operation = "verify" if action == "verify_without_scope" else action
    before, after, calls, error = auth_process(issuer, connection.connection_id, operation)
    assert not before and error is None
    if action == "verify":
        assert after and calls == [[JWKS, {}]]
        assert model_bearer(issuer.manager(), connection) == "Bearer access-fixture-0"
    elif action == "revoke":
        assert not after and [path for path, _ in calls] == [DISCOVERY, REVOKE]
        assert calls[-1][1]["token"] == ["refresh-fixture-0"]
    else:
        assert not after and calls == [[JWKS, {}]]
        with pytest.raises(ChatGPTAuthError, match="not authorized"):
            model_bearer(issuer.manager(), connection)


@pytest.mark.parametrize("reauthorize", [False, True])
def test_pending_grant_survives_one_atomic_replace_failure(issuer, monkeypatch, reauthorize):
    manager = issuer.manager()
    previous = manager.connect() if reauthorize else None
    original_replace = os.replace
    failed_records = []

    def fail_first_grant_replace(source, target):
        candidate = json.loads(Path(source).read_text(encoding="utf-8"))
        if candidate.get("pending_grant") is not None and not failed_records:
            failed_records.append(candidate)
            raise OSError("private fixture disk failure")
        return original_replace(source, target)

    issuer.exchange_tokens = ("access-fixture-retry", "refresh-fixture-retry")
    issuer.jwks_action = lambda _request: httpx.Response(503)
    monkeypatch.setattr(os, "replace", fail_first_grant_replace)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        manager.connect(previous.connection_id if previous else None)

    [connection] = issuer.manager().connections()
    assert not connection.authorized
    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert failed_records == [record]
    pending = record["pending_grant"]
    assert pending["identity_pending"] is True
    assert pending["response"]["refresh_token"] == "refresh-fixture-retry"
    if previous:
        assert record["tokens"]["refresh_token"] == "refresh-fixture-0"
    else:
        assert record["tokens"] is None
    before, after, calls, error = auth_process(issuer, connection.connection_id, "verify")
    assert not before and after and calls == [[JWKS, {}]] and error is None
    assert model_bearer(issuer.manager(), connection) == "Bearer access-fixture-retry"


@pytest.mark.parametrize("saved_grant", [None, "verified", "pending"])
@pytest.mark.parametrize("status", [200, 503])
def test_persistent_pre_fsync_grant_failure_attempts_revocation(
    issuer, monkeypatch, saved_grant, status
):
    manager = issuer.manager()
    previous = None
    if saved_grant == "verified":
        previous = manager.connect()
    if saved_grant == "pending":
        issuer.jwks_action = lambda _request: httpx.Response(503)
        with pytest.raises(ChatGPTAuthError, match="request failed"):
            manager.connect()
        [previous] = manager.connections()
        record_path = issuer.directory / f"{previous.connection_id}.json"
        original = record_path.read_bytes()
    CredentialStore(issuer.directory).host_id()
    attempts = 0

    def fail_every_fsync(_descriptor):
        nonlocal attempts
        attempts += 1
        raise OSError("private fixture disk failure")

    issuer.exchange_tokens = ("access-fixture-unsaved", "refresh-fixture-unsaved")
    issuer.revoke_status = status
    monkeypatch.setattr(os, "fsync", fail_every_fsync)
    match = "unsaved ChatGPT grant was revoked" if status == 200 else "revocation was not confirmed"
    expected_error = CredentialError if status == 200 else ChatGPTManualDisconnectRequired
    with pytest.raises(CredentialError, match=match) as error:
        manager.connect(
            previous.connection_id if previous else None, force_consent=saved_grant == "pending"
        )

    assert type(error.value) is expected_error
    assert attempts == 2
    revocations = [form["token"] for path, form in issuer.calls if path == REVOKE]
    assert revocations == ["refresh-fixture-unsaved"] * (1 if status == 200 else 3)
    assert "fixture" not in str(error.value)
    assert not list(issuer.directory.glob(".pending-*"))
    if previous:
        assert issuer.manager().connections() == [previous]
        if saved_grant == "pending":
            assert record_path.read_bytes() == original
        else:
            assert model_bearer(issuer.manager(), previous) == "Bearer access-fixture-0"
    else:
        assert issuer.manager().connections() == []


def test_persistent_grant_replace_failure_retains_the_complete_stage(issuer, monkeypatch):
    CredentialStore(issuer.directory).host_id()
    attempts = []

    def fail_every_replace(source, _target):
        attempts.append(Path(source))
        raise OSError("private fixture disk failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_every_replace)
        with pytest.raises(CredentialError, match="Could not confirm durable storage"):
            issuer.manager().connect()

    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert attempts[0].exists()
    assert not any(path == REVOKE for path, _ in issuer.calls)
    [connection] = issuer.manager().connections()
    assert not connection.authorized
    assert issuer.manager().connect(connection.connection_id).authorized
    assert not attempts[0].exists()


@pytest.mark.parametrize("interrupt", [DISCOVERY, REVOKE])
def test_sign_out_resumes_after_process_exit(issuer, interrupt):
    connection = issuer.manager().connect()
    auth_process(issuer, connection.connection_id, "revoke", interrupt=interrupt)
    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["tokens"] is None
    assert record["revocation_token"] == "refresh-fixture-0"

    before, after, calls, error = auth_process(issuer, connection.connection_id, "revoke")
    assert not before and not after and error is None
    assert [path for path, _ in calls] == [DISCOVERY, REVOKE]
    assert calls[-1][1]["token"] == ["refresh-fixture-0"]
    assert json.loads(record_path.read_text(encoding="utf-8"))["revocation_token"] is None


def test_registration_replay_reauthorization_and_logout(issuer, caplog, capsys):
    def attempt_untrusted_callbacks(reply):
        assert issuer.callback({**reply, "state": "wrong-state"}) == 400
        assert issuer.callback({**reply, "code": ["first", "second"]}) == 400
        assert issuer.callback({**reply, "error": "access_denied"}) == 400
        assert issuer.callback({**reply, "iss": "https://external.invalid"}) == 400
        assert issuer.callback(reply, host="external.invalid") == 400
        assert issuer.callback(reply) == 200
        assert issuer.callback(reply) == 409
        return False

    issuer.callback_action = attempt_untrusted_callbacks
    manager = issuer.manager()
    connection = manager.connect()
    assert connection.authorized
    assert issuer.manager().connections() == [connection]
    assert model_bearer(manager, connection) == "Bearer access-fixture-0"
    issuer.callback_action = lambda _reply: None
    manager.sign_out(connection.connection_id)
    assert not manager.connections()[0].authorized
    with pytest.raises(ChatGPTAuthError, match="not authorized"):
        model_bearer(manager, connection)
    assert manager.connect(connection.connection_id) == connection
    assert issuer.auths[0]["ext_agent_host_id"] == issuer.auths[1]["ext_agent_host_id"]
    for field in ("state", "nonce", "code_challenge"):
        assert issuer.auths[0][field] != issuer.auths[1][field]
    logged = caplog.text + capsys.readouterr().err
    for private in ("code-fixture", "private-fixture", "access-fixture", "refresh-fixture"):
        assert private not in logged
        assert private not in repr(connection)


@pytest.mark.parametrize(
    "reply_change, expected",
    [
        ({"error": "access_denied", "code": None}, "consent was denied"),
        ({"client_id": None}, "expected OpenAI client ID"),
        ({"client_id": "dynamic_agent_client"}, "expected OpenAI client ID"),
    ],
)
def test_callback_failures_do_not_exchange(issuer, reply_change, expected):
    def update(reply):
        for key, value in reply_change.items():
            if value is None:
                reply.pop(key, None)
            else:
                reply[key] = value

    issuer.callback_action = update
    with pytest.raises(ChatGPTAuthError, match=expected):
        issuer.manager().connect()
    assert not issuer.calls
    assert issuer.manager().connections() == []


@pytest.mark.parametrize(
    "claim, value",
    [
        ("iss", "https://external.invalid"),
        ("aud", "oaiapp_other"),
        ("exp", 1),
        ("nonce", "wrong-nonce"),
        ("sub", ""),
        ("azp", "oaiapp_other"),
        ("bad_signature", True),
    ],
)
def test_invalid_signed_identity_remains_revocable(issuer, claim, value):
    if claim == "bad_signature":
        issuer.bad_signature = value
    else:
        issuer.claims[claim] = value
    with pytest.raises(ChatGPTAuthError, match="invalid identity token"):
        issuer.manager().connect()
    [connection] = issuer.manager().connections()
    assert not connection.authorized
    before, after, _, error = auth_process(issuer, connection.connection_id, "verify")
    assert not before and not after and "invalid identity token" in error
    before, after, calls, error = auth_process(issuer, connection.connection_id, "revoke")
    assert not before and not after and error is None
    assert calls[-1][1]["token"] == ["refresh-fixture-0"]


@pytest.mark.parametrize(
    "claims, authorized, sleeps",
    [
        ({}, True, [0.5]),
        ({"iat": 10_002}, False, [0.5]),
        ({"exp": 10_000}, False, [0.5]),
        ({"nonce": "wrong-nonce"}, False, [0.5]),
        ({"iat": 9_999, "exp": 9_999}, False, []),
    ],
    ids=["transient-iat", "persistent-iat", "expires-during-wait", "wrong-nonce", "expired"],
)
def test_identity_retries_only_immature_signature(issuer, monkeypatch, claims, authorized, sleeps):
    class IssuerDateTime:
        @staticmethod
        def now(tz):
            return datetime.fromtimestamp(9_999.55 + sum(issuer.sleeps), tz)

    monkeypatch.setattr(jwt.api_jwt, "datetime", IssuerDateTime)
    issuer.claims = {"iat": 10_000, "exp": 10_060, **claims}
    manager = issuer.manager()

    if authorized:
        assert manager.connect().authorized
    else:
        with pytest.raises(ChatGPTAuthError, match="invalid identity token"):
            manager.connect()
        [connection] = manager.connections()
        assert not connection.authorized

    assert issuer.sleeps == sleeps
    assert issuer.calls.count((JWKS, {})) == 1


@pytest.mark.parametrize(
    "bad_field, bad_value", [("id_token", None), ("access_token", "bad token")]
)
def test_malformed_exchange_remains_revocable(issuer, bad_field, bad_value):
    issuer.token_claims[bad_field] = bad_value
    with pytest.raises(ChatGPTAuthError):
        issuer.manager().connect()
    [connection] = issuer.manager().connections()
    assert not connection.authorized
    before, after, calls, error = auth_process(issuer, connection.connection_id, "revoke")
    assert not before and not after and error is None
    assert calls[-1][1]["token"] == ["refresh-fixture-0"]


@pytest.mark.parametrize("force_consent", [False, True])
def test_reauthorization_cannot_replace_the_account(issuer, force_consent):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.callback_action = lambda reply: reply.update(client_id="oaiapp_other")
    with pytest.raises(ChatGPTAuthError, match="expected OpenAI client ID"):
        manager.connect(connection.connection_id)
    assert model_bearer(manager, connection) == "Bearer access-fixture-0"
    issuer.callback_action = lambda _reply: None
    if force_consent:
        issuer.exchange_tokens = ("access-fixture-pending", "refresh-fixture-pending")
        issuer.bad_signature = True
        with pytest.raises(ChatGPTAuthError, match="invalid identity token"):
            manager.connect(connection.connection_id)
        issuer.bad_signature = False
    issuer.claims["sub"] = "different-fixture-subject"
    issuer.exchange_tokens = ("access-fixture-rejected", "refresh-fixture-rejected")
    with pytest.raises(ChatGPTAuthError, match="account does not match"):
        manager.connect(connection.connection_id, force_consent=force_consent)
    store = CredentialStore(issuer.directory)
    with store.locked(connection.connection_id):
        saved = store.read(connection.connection_id)
    assert saved.subject == "private-fixture-subject"
    assert saved.tokens.access_token == "access-fixture-0"
    before, after, _, error = auth_process(issuer, connection.connection_id, "verify")
    assert not before and not after and "account does not match" in error
    before, after, calls, error = auth_process(issuer, connection.connection_id, "revoke")
    assert not before and not after and error is None
    expected = ["refresh-fixture-0", "refresh-fixture-rejected"]
    if force_consent:
        expected.append("refresh-fixture-pending")
    assert [form["token"][0] for path, form in calls if path == REVOKE] == expected


@pytest.mark.parametrize("action", ["verify", "revoke"])
def test_reauthorization_keeps_all_distinct_grants_across_restart(issuer, action):
    manager = issuer.manager()
    connection = manager.connect()
    connection_id = connection.connection_id
    issuer.exchange_tokens = ("access-fixture-1", "refresh-fixture-1")
    manager.connect(connection_id)
    issuer.exchange_tokens = ("access-fixture-2", "refresh-fixture-2")
    issuer.jwks_action = lambda _request: httpx.Response(503)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        manager.connect(connection_id)
    store = CredentialStore(issuer.directory)
    with store.locked(connection_id):
        saved = store.read(connection_id)
    assert saved.tokens.refresh_token == "refresh-fixture-1"
    assert saved.pending_grant.refresh_token == "refresh-fixture-2"
    assert saved.revocation_backlog == ("refresh-fixture-0",)
    before, after, calls, error = auth_process(issuer, connection_id, "model")
    assert not before and not after and not calls and "not authorized" in error

    if action == "verify":
        before, after, calls, error = auth_process(issuer, connection_id, "verify")
        assert not before and after and calls == [[JWKS, {}]] and error is None
        assert model_bearer(issuer.manager(), connection) == "Bearer access-fixture-2"
        expected = ["refresh-fixture-2", "refresh-fixture-0", "refresh-fixture-1"]
    else:
        expected = ["refresh-fixture-1", "refresh-fixture-2", "refresh-fixture-0"]

    failed_token = expected[1]
    before, after, calls, error = auth_process(
        issuer, connection_id, "revoke", unconfirmed=failed_token
    )
    assert before == (action == "verify")
    assert not after and "revocation was not confirmed" in error
    assert [form["token"][0] for path, form in calls if path == REVOKE] == [
        expected[0],
        failed_token,
        failed_token,
        failed_token,
    ]
    with store.locked(connection_id):
        saved = store.read(connection_id)
    assert saved.tokens is None and saved.pending_grant is None
    assert saved.revocation_token == failed_token
    assert saved.revocation_backlog == (expected[2],)
    before, after, calls, error = auth_process(issuer, connection_id, "revoke")
    assert not before and not after and error is None
    assert [form["token"][0] for path, form in calls if path == REVOKE] == expected[1:]


def test_scope_comes_from_exchange_not_callback(issuer):
    issuer.granted_scope = "openid offline_access"
    manager = issuer.manager()
    connection = manager.connect()
    assert not connection.authorized
    with pytest.raises(ChatGPTAuthError, match="not authorized"):
        model_bearer(manager, connection)
    issuer.granted_scope = DIRECT
    assert manager.connect(connection.connection_id).authorized
    assert issuer.auths[-1]["prompt"] == "consent"


def test_forced_consent_reuses_the_saved_client_without_changing_default_connect(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    assert "prompt" not in issuer.auths[-1]

    assert manager.connect(connection.connection_id, force_consent=True) == connection
    assert issuer.auths[-1]["client_id"] == CLIENT_ID
    assert issuer.auths[-1]["prompt"] == "consent"

    assert manager.connect(connection.connection_id) == connection
    assert issuer.auths[-1]["client_id"] == CLIENT_ID
    assert "prompt" not in issuer.auths[-1]


@pytest.mark.parametrize("outcome", ["accepted", "declined", "jwks_unavailable"])
def test_forced_consent_after_initial_jwks_failure(issuer, outcome):
    issuer.jwks_action = lambda _request: httpx.Response(503)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        issuer.manager().connect(force_consent=True)

    restarted = issuer.manager()
    [pending] = restarted.connections()
    assert not pending.authorized
    if outcome != "jwks_unavailable":
        issuer.jwks_action = lambda _request: None
    issuer.exchange_tokens = ("access-fixture-fresh", "refresh-fixture-fresh")
    calls_before_consent = len(issuer.calls)

    if outcome == "declined":
        record_path = issuer.directory / f"{pending.connection_id}.json"
        original = record_path.read_bytes()

        def decline(reply):
            reply.pop("code")
            reply["error"] = "access_denied"

        issuer.callback_action = decline
        with pytest.raises(ChatGPTConsentDenied):
            restarted.connect(pending.connection_id, force_consent=True)
        assert issuer.calls[calls_before_consent:] == []
        assert record_path.read_bytes() == original
        assert restarted.connections() == [pending]
        with pytest.raises(ChatGPTAuthError, match="not authorized"):
            model_bearer(restarted, pending)
    else:
        if outcome == "jwks_unavailable":
            with pytest.raises(ChatGPTAuthError, match="request failed"):
                restarted.connect(pending.connection_id, force_consent=True)
            assert restarted.connections() == [pending]
            with pytest.raises(ChatGPTAuthError, match="not authorized"):
                model_bearer(restarted, pending)
        else:
            connection = restarted.connect(pending.connection_id, force_consent=True)
            assert connection.connection_id == pending.connection_id
            assert connection.authorized
            assert model_bearer(restarted, connection) == "Bearer access-fixture-fresh"
        assert [path for path, _ in issuer.calls[calls_before_consent:]] == [
            "/api/accounts/oauth/token",
            JWKS,
        ]

    assert len(issuer.auths) == 2
    assert issuer.auths[-1]["client_id"] == CLIENT_ID
    assert issuer.auths[-1]["prompt"] == "consent"
    expected_revocations = ["refresh-fixture-0"]
    if outcome != "declined":
        expected_revocations.insert(0, "refresh-fixture-fresh")
    _, after, calls, error = auth_process(issuer, pending.connection_id, "revoke")
    assert not after and error is None
    assert [form["token"][0] for path, form in calls if path == REVOKE] == expected_revocations


def test_forced_consent_supersedes_expired_pending_identity(issuer, monkeypatch):
    start = issuer.time

    class IssuerDateTime:
        @staticmethod
        def now(tz):
            return datetime.fromtimestamp(time.time() + issuer.time - start, tz)

    monkeypatch.setattr(jwt.api_jwt, "datetime", IssuerDateTime)
    issuer.jwks_action = lambda _request: httpx.Response(503)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        issuer.manager().connect(force_consent=True)

    restarted = issuer.manager()
    [pending] = restarted.connections()
    issuer.time += 90
    issuer.jwks_action = lambda _request: None
    with pytest.raises(ChatGPTAuthError, match="invalid identity token"):
        restarted.connect(pending.connection_id)
    assert len(issuer.auths) == 1
    assert restarted.connections() == [pending]

    issuer.claims["exp"] = int(time.time()) + 150
    issuer.exchange_tokens = ("access-fixture-fresh", "refresh-fixture-fresh")
    connection = restarted.connect(pending.connection_id, force_consent=True)
    assert connection.connection_id == pending.connection_id
    assert connection.authorized
    assert issuer.auths[-1]["client_id"] == CLIENT_ID
    assert issuer.auths[-1]["prompt"] == "consent"
    assert model_bearer(restarted, connection) == "Bearer access-fixture-fresh"
    _, after, calls, error = auth_process(issuer, pending.connection_id, "revoke")
    assert not after and error is None
    assert [form["token"][0] for path, form in calls if path == REVOKE] == [
        "refresh-fixture-fresh",
        "refresh-fixture-0",
    ]


def test_restricted_client_blocks_redirects_and_other_requests(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    auth = manager.auth_for(connection.connection_id)
    sent = []

    def transport(request):
        assert request.headers["Authorization"] == "Bearer access-fixture-0"
        sent.append(request.url)
        return httpx.Response(307, headers={"Location": "/v1/other"})

    with auth.client(transport=httpx.MockTransport(transport)) as client:
        for url in (
            "https://api.openai.com.evil.invalid/v1/models",
            "https://api.openai.com:444/v1/models",
            "http://api.openai.com/v1/models",
            "https://user:pass@api.openai.com/v1/models",
            "/v1/models?x=1",
            "/v1/other",
        ):
            with pytest.raises(ChatGPTAuthError, match="outside"):
                client.get(url)
        with pytest.raises(ChatGPTAuthError, match="outside"):
            client.get("/v1/models", headers={"Host": "external.invalid"})
        with pytest.raises(ChatGPTAuthError, match="redirect"):
            client.get("/v1/models", follow_redirects=True)
    assert len(sent) == 1
    with httpx.Client(auth=auth, transport=httpx.MockTransport(transport)) as unmanaged:
        with pytest.raises(ChatGPTAuthError, match=r"client\(\)"):
            unmanaged.get("https://api.openai.com/v1/models")
    assert len(sent) == 1


def test_plan_transport_pins_tcp_tls_and_http_target(issuer, monkeypatch):
    manager = issuer.manager()
    connection = manager.connect()
    auth = manager.auth_for(connection.connection_id)
    writes = []
    connects = []
    handshakes = []

    class FixtureStream(httpcore.NetworkStream):
        def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            assert ssl_context.check_hostname
            handshakes.append(server_hostname)
            return self

        def write(self, buffer, timeout=None):
            writes.append(buffer)

        def read(self, max_bytes, timeout=None):
            return b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"

        def close(self):
            return None

    def connect_tcp(_backend, host, port, timeout, local_address, socket_options):
        connects.append((host, port, timeout, local_address))
        return FixtureStream()

    def inject_extensions(request):
        request.extensions.update(
            sni_hostname="alternate.invalid",
            target=b"/v1/other",
            proxy="https://alternate.invalid",
            trace=lambda *_: pytest.fail("Transport trace received live request metadata"),
        )

    monkeypatch.setattr("httpcore._backends.sync.SyncBackend.connect_tcp", connect_tcp)
    monkeypatch.setenv("HTTPS_PROXY", "https://alternate.invalid")
    with auth.client(timeout=7) as client:
        client.event_hooks["request"].append(inject_extensions)
        assert client.get("/v1/models").status_code == 200
        client.event_hooks["request"].append(
            lambda request: setattr(
                request, "url", httpx.URL("https://alternate.invalid/v1/models")
            )
        )
        with pytest.raises(ChatGPTAuthError, match="outside"):
            client.get("/v1/models")

    assert connects == [("api.openai.com", 443, 7, None)]
    assert handshakes == ["api.openai.com"]
    wire = b"".join(writes).lower()
    assert wire.startswith(b"get /v1/models http/1.1\r\n")
    assert b"\r\nauthorization: bearer access-fixture-0\r\n" in wire

    with httpx.HTTPTransport(proxy="https://alternate.invalid") as proxy:
        with pytest.raises(ChatGPTAuthError, match="transport"):
            auth.client(transport=proxy)


def test_refresh_rotates_once_and_logout_revokes_the_replacement(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    entered = threading.Event()
    release = threading.Event()

    def hold_refresh():
        entered.set()
        assert release.wait(5)

    issuer.refresh_action = hold_refresh
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(model_bearer, issuer.manager(), connection)
        assert entered.wait(5)
        second = pool.submit(model_bearer, issuer.manager(), connection)
        release.set()
        assert first.result(5) == second.result(5) == "Bearer access-fixture-rotated"
    manager.sign_out(connection.connection_id)
    assert sum(form.get("grant_type") == "refresh_token" for _, form in issuer.calls) == 1
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-rotated"


@pytest.mark.parametrize("write_failure", ["fsync", "replace"])
@pytest.mark.parametrize("response", ["valid", "malformed"])
def test_rotated_refresh_survives_transient_persistence_failure_and_restart(
    issuer, monkeypatch, write_failure, response
):
    manager = issuer.manager()
    connection = manager.connect()
    connection_id = connection.connection_id
    issuer.time += 3600
    if response == "malformed":
        issuer.token_claims["access_token"] = "invalid token"
    else:
        issuer.token_claims["id_token"] = issuer.identity_token()

    failures = []
    original_replace = os.replace
    original_fsync = os.fsync
    record_path = issuer.directory / f"{connection_id}.json"

    def fail_once_replace(source, target):
        if Path(target) == record_path and not failures:
            failures.append("replace")
            raise OSError("private fixture replace failure")
        return original_replace(source, target)

    def fail_once_fsync(descriptor):
        refreshed = any(
            path == "/api/accounts/oauth/token" and form.get("grant_type") == "refresh_token"
            for path, form in issuer.calls
        )
        if refreshed and not failures:
            failures.append("fsync")
            raise OSError("private fixture fsync failure")
        return original_fsync(descriptor)

    with monkeypatch.context() as patch:
        if write_failure == "replace":
            patch.setattr(os, "replace", fail_once_replace)
        else:
            patch.setattr(os, "fsync", fail_once_fsync)
        if response == "malformed":
            with pytest.raises(ChatGPTAuthError, match="invalid ChatGPT session credentials"):
                model_bearer(manager, connection)
        else:
            assert model_bearer(manager, connection) == "Bearer access-fixture-rotated"

    assert failures == [write_failure]
    restarted = issuer.manager()
    [saved] = restarted.connections()
    assert saved.connection_id == connection_id
    assert saved.authorized is (response == "valid")
    restarted.sign_out(connection_id)
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-rotated"
    assert not restarted.connections()[0].authorized


@pytest.mark.parametrize("jwks_failure", ["503", "timeout", "dns"])
@pytest.mark.parametrize("recovery", ["retry", "revoke"])
def test_rotated_tokens_survive_failed_jwks_validation(issuer, jwks_failure, recovery):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    issuer.token_claims["id_token"] = issuer.identity_token()
    record_path = issuer.directory / f"{connection.connection_id}.json"

    def unavailable_jwks(request):
        saved = json.loads(record_path.read_text(encoding="utf-8"))["tokens"]
        assert saved["refresh_token"] == "refresh-fixture-rotated"
        assert saved["identity_pending"] is True
        if jwks_failure == "503":
            return httpx.Response(503)
        error = httpx.ReadTimeout if jwks_failure == "timeout" else httpx.ConnectError
        raise error("offline fixture", request=request)

    issuer.jwks_action = unavailable_jwks
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        model_bearer(manager, connection)

    restarted = issuer.manager()
    calls_before_restart = len(issuer.calls)
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        model_bearer(restarted, connection)
    assert issuer.calls[calls_before_restart:] == [("/.well-known/jwks.json", {})]
    assert not restarted.connections()[0].authorized

    if recovery == "retry":
        issuer.jwks_action = lambda _request: None
        calls_before_retry = len(issuer.calls)
        assert model_bearer(restarted, connection) == "Bearer access-fixture-rotated"
        assert issuer.calls[calls_before_retry:] == [("/.well-known/jwks.json", {})]
        assert issuer.manager().connections()[0].authorized
    restarted.sign_out(connection.connection_id)
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-rotated"
    assert sum(form.get("grant_type") == "refresh_token" for _, form in issuer.calls) == 1
    assert not restarted.connections()[0].authorized


@pytest.mark.parametrize("invalid", ["access_token", "subject"])
def test_rejected_rotated_session_can_still_be_revoked(issuer, invalid):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    if invalid == "subject":
        issuer.claims["sub"] = "different-fixture-subject"
        issuer.token_claims["id_token"] = issuer.identity_token()
    else:
        issuer.token_claims["access_token"] = "invalid token"
    with pytest.raises(ChatGPTAuthError):
        model_bearer(manager, connection)
    restarted = issuer.manager()
    assert not restarted.connections()[0].authorized
    with pytest.raises(ChatGPTAuthError):
        model_bearer(restarted, connection)

    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    stored_refresh = (
        record["revocation_token"]
        if invalid == "access_token"
        else record["tokens"]["refresh_token"]
    )
    assert stored_refresh == "refresh-fixture-rotated"
    calls_before_sign_out = len(issuer.calls)
    restarted.sign_out(connection.connection_id)
    assert issuer.calls[calls_before_sign_out:] == [
        ("/.well-known/openid-configuration", {}),
        (
            "/api/accounts/oauth/revoke",
            {"token": stored_refresh, "token_type_hint": "refresh_token", "client_id": CLIENT_ID},
        ),
    ]
    cleared = json.loads(record_path.read_text(encoding="utf-8"))
    assert cleared["tokens"] is None
    assert cleared["revocation_token"] is None


@pytest.mark.parametrize("bad_value", [None, 0, "false"])
def test_saved_identity_pending_requires_a_boolean(issuer, bad_value):
    connection = issuer.manager().connect()
    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["tokens"]["identity_pending"] = bad_value
    record_path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(CredentialError, match="Invalid saved ChatGPT connection"):
        model_bearer(issuer.manager(), connection)


@pytest.mark.parametrize(
    ("bad_value", "with_session"), [("", False), (123, False), ("refresh-fixture-conflict", True)]
)
def test_saved_revocation_token_requires_a_nonempty_string_without_session(
    issuer, bad_value, with_session
):
    connection = issuer.manager().connect()
    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["revocation_token"] = bad_value
    if not with_session:
        record["tokens"] = None
    record_path.write_text(json.dumps(record), encoding="utf-8")

    calls_before_sign_out = len(issuer.calls)
    with pytest.raises(CredentialError, match="Invalid saved ChatGPT connection"):
        issuer.manager().sign_out(connection.connection_id)
    assert issuer.calls[calls_before_sign_out:] == []


def test_saved_session_without_rotation_fields_remains_usable(issuer):
    connection = issuer.manager().connect()
    record_path = issuer.directory / f"{connection.connection_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    del record["tokens"]["identity_pending"]
    del record["revocation_token"]
    record_path.write_text(json.dumps(record), encoding="utf-8")

    restarted = issuer.manager()
    assert restarted.connections() == [connection]
    assert model_bearer(restarted, connection) == "Bearer access-fixture-0"


def test_sign_out_serializes_with_renewal(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    entered = threading.Event()
    release = threading.Event()

    def hold_revocation():
        record_path = issuer.directory / f"{connection.connection_id}.json"
        assert json.loads(record_path.read_text(encoding="utf-8"))["tokens"] is None
        entered.set()
        assert release.wait(5)

    issuer.revoke_action = hold_revocation
    with ThreadPoolExecutor(2) as pool:
        logout = pool.submit(manager.sign_out, connection.connection_id)
        assert entered.wait(5)
        request = pool.submit(model_bearer, issuer.manager(), connection)
        release.set()
        logout.result(5)
        with pytest.raises(ChatGPTAuthError, match="not authorized"):
            request.result(5)
    assert not any(form.get("grant_type") == "refresh_token" for _, form in issuer.calls)


def test_request_paused_after_auth_cannot_dispatch_after_sign_out(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    entered_hook = threading.Event()
    release_hook = threading.Event()
    dispatched = []

    def pause_after_auth(_request):
        entered_hook.set()
        assert release_hook.wait(5)

    def model(request):
        dispatched.append(request.headers.get("Authorization"))
        return httpx.Response(200)

    with (
        manager.auth_for(connection.connection_id).client(
            transport=httpx.MockTransport(model)
        ) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        client.event_hooks["request"].append(pause_after_auth)
        request = pool.submit(client.get, "/v1/models")
        try:
            assert entered_hook.wait(5)
            issuer.revoke_status = 503
            with pytest.raises(ChatGPTAuthError, match="revocation was not confirmed"):
                issuer.manager().sign_out(connection.connection_id)
            assert not manager.connections()[0].authorized
        finally:
            release_hook.set()
        with pytest.raises(ChatGPTAuthError, match="not authorized"):
            request.result(5)
    assert not dispatched


def test_model_dispatch_holds_the_same_lock_as_sign_out(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    lock_path = issuer.directory / f"{connection.connection_id}.lock"

    def model(request):
        assert request.headers["Authorization"] == "Bearer access-fixture-0"
        with pytest.raises(Timeout), FileLock(lock_path, timeout=0, preserve_lock_file=True):
            pytest.fail("The transport must hold the credential lock during dispatch")
        return httpx.Response(200)

    with manager.auth_for(connection.connection_id).client(
        transport=httpx.MockTransport(model)
    ) as client:
        assert client.get("/v1/models").status_code == 200
    issuer.manager().sign_out(connection.connection_id)
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-0"


def test_temporary_refresh_failure_preserves_session_and_terminal_failure_clears(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    issuer.token_status = 503
    with pytest.raises(ChatGPTAuthError, match="request failed"):
        model_bearer(manager, connection)
    assert manager.connections()[0].authorized
    issuer.token_status = 400
    with pytest.raises(ChatGPTAuthError, match="expired or was revoked"):
        model_bearer(manager, connection)
    assert not manager.connections()[0].authorized


@pytest.mark.parametrize("foreign_endpoint", [False, True])
def test_unconfirmed_revocation_clears_locally_and_is_redacted(issuer, foreign_endpoint):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.revoke_status = 503
    if foreign_endpoint:
        issuer.revocation_endpoint = "https://auth.openai.com.external.invalid/revoke"
    with pytest.raises(ChatGPTAuthError, match="revocation was not confirmed") as error:
        manager.sign_out(connection.connection_id)
    assert "refresh-fixture" not in str(error.value)
    assert not manager.connections()[0].authorized
    assert issuer.sleeps == ([] if foreign_endpoint else [0.25, 0.5])


def test_reauthorization_resumes_pending_logout_before_opening_browser(issuer):
    connection = issuer.manager().connect()
    connection_id = connection.connection_id
    issuer.revoke_status = 503
    with pytest.raises(ChatGPTAuthError, match="revocation was not confirmed"):
        issuer.manager().sign_out(connection_id)
    with pytest.raises(ChatGPTAuthError, match="revocation was not confirmed"):
        issuer.manager().connect(connection_id)
    assert len(issuer.auths) == 1
    assert not issuer.manager().connections()[0].authorized

    issuer.revoke_status = 200
    issuer.exchange_tokens = ("access-fixture-reconnected", "refresh-fixture-reconnected")
    calls_before_connect = len(issuer.calls)
    assert issuer.manager().connect(connection_id).authorized
    calls = issuer.calls[calls_before_connect:]
    assert [path for path, _ in calls] == [DISCOVERY, REVOKE, "/api/accounts/oauth/token", JWKS]
    assert calls[1][1]["token"] == "refresh-fixture-0"
    assert model_bearer(issuer.manager(), connection) == "Bearer access-fixture-reconnected"


def test_failed_local_sign_out_reports_failure_before_remote_revocation(issuer, monkeypatch):
    manager = issuer.manager()
    connection = manager.connect()

    def failed_replace(source, target):
        raise OSError("private fixture disk failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", failed_replace)
        with pytest.raises(CredentialError, match="Could not clear the local ChatGPT session"):
            manager.sign_out(connection.connection_id)
    assert not manager.connections()[0].authorized
    assert not any(path.endswith("/revoke") for path, _ in issuer.calls)
    manager.sign_out(connection.connection_id)
    assert not manager.connections()[0].authorized
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-0"


def test_oauth_redirect_is_not_followed(issuer):
    issuer.token_status = 307
    issuer.token_error = "private-fixture-error"
    with pytest.raises(ChatGPTAuthError, match="request failed") as error:
        issuer.manager().connect()
    assert "private-fixture-error" not in str(error.value)
    assert len(issuer.calls) == 1


def test_credentials_remain_private_and_failed_replace_preserves_record(issuer, monkeypatch):
    manager = issuer.manager()
    connection = manager.connect()
    record_path = issuer.directory / f"{connection.connection_id}.json"
    original = record_path.read_bytes()
    if os.name == "nt":
        # Reading the existing record verifies the native owner and DACL.
        assert manager.connections() == [connection]
    else:
        assert stat.S_IMODE(issuer.directory.stat().st_mode) == 0o700
        assert stat.S_IMODE(record_path.stat().st_mode) == 0o600

    def failed_replace(source, target):
        assert Path(target) == record_path
        raise OSError("fixture disk failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", failed_replace)
        issuer.time += 3600
        with pytest.raises(CredentialError, match="staged private ChatGPT credential"):
            model_bearer(manager, connection)
        assert record_path.read_bytes() == original
        [stage_file] = issuer.directory.glob(f".pending-{connection.connection_id}.json-*")
        assert stage_file.exists()
    assert model_bearer(issuer.manager(), connection) == "Bearer access-fixture-rotated"
    assert not stage_file.exists()


def test_store_rejects_checkout_directory():
    directory = Path(__file__).resolve().parents[2] / "no-fixture-credentials"
    with pytest.raises(CredentialError, match="outside the checkout"):
        CredentialStore(directory).host_id()
    assert not directory.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows directory junctions")
def test_store_rejects_ancestor_junction_before_creating_directories(tmp_path):
    import _winapi

    target = tmp_path / "target"
    target.mkdir()
    junction = tmp_path / "junction"
    _winapi.CreateJunction(str(target), str(junction))
    try:
        directory = junction / "missing-parent" / "chatgpt"
        with pytest.raises(CredentialError, match="ancestors cannot be reparse points"):
            CredentialStore(directory).host_id()
        assert not list(target.iterdir())
    finally:
        junction.rmdir()


def test_lock_contends_with_another_process(issuer):
    connection = issuer.manager().connect()
    store = CredentialStore(issuer.directory)
    lock_path = issuer.directory / f"{connection.connection_id}.lock"
    script = (
        "import sys\n"
        "from filelock import FileLock, Timeout\n"
        "try:\n"
        "    with FileLock(sys.argv[1], timeout=0, preserve_lock_file=True):\n"
        "        pass\n"
        "except Timeout:\n"
        "    sys.exit(3)\n"
    )
    command = [sys.executable, "-c", script, str(lock_path)]
    with store.locked(connection.connection_id):
        assert subprocess.run(command, timeout=5, check=False).returncode == 3
    assert subprocess.run(command, timeout=5, check=False).returncode == 0


def test_refresh_dropped_scope_blocks_models(issuer):
    manager = issuer.manager()
    connection = manager.connect()
    issuer.time += 3600
    issuer.granted_scope = "openid offline_access"
    with pytest.raises(ChatGPTAuthError, match="not authorized"):
        model_bearer(manager, connection)
    assert not manager.connections()[0].authorized
    manager.sign_out(connection.connection_id)
    assert issuer.calls[-1][1]["token"] == "refresh-fixture-rotated"
