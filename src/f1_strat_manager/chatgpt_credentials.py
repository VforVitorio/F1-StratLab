"""Private, per-connection storage for Sign in with ChatGPT."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypeVar
from uuid import UUID, uuid4

from filelock import FileLock, Timeout


class CredentialError(RuntimeError):
    """The local credential store is unavailable or is not private."""


class PendingWriteError(CredentialError):
    """A complete replacement exists, but its commit could not be confirmed."""


_Record = TypeVar("_Record")
_CONNECTION_ID = re.compile(r"[0-9a-f]{64}")
_PENDING_CONNECTION = re.compile(r"\.pending-([0-9a-f]{64})\.json-.+")
_INVALID_RECORD = (KeyError, TypeError, ValueError, OverflowError)


@dataclass(frozen=True, repr=False)
class Tokens:
    access_token: str
    refresh_token: str | None
    id_token: str
    nonce: str
    expires_at: float
    scopes: tuple[str, ...]
    identity_pending: bool = False


_GRANT_FIELDS = ("id_token", "access_token", "refresh_token", "expires_in", "scope", "token_type")


@dataclass(frozen=True, repr=False)
class PendingGrant:
    """Keep the exchange recoverable until its identity and scopes are verified."""

    nonce: str
    received_at: float
    response: dict[str, str | int | None]
    identity_pending: bool = True

    @classmethod
    def from_exchange(cls, nonce: str, received_at: float, data: dict) -> PendingGrant:
        """Keep only credential fields, preserving a refresh token in malformed responses."""
        response: dict[str, str | int | None] = {}
        for field in _GRANT_FIELDS:
            value = data.get(field, "" if field == "scope" else None)
            expected_type = int if field == "expires_in" else str
            response[field] = value if type(value) is expected_type else None
        return cls(nonce, received_at, response)

    @property
    def refresh_token(self) -> str | None:
        token = self.response.get("refresh_token")
        return token if isinstance(token, str) and token else None


@dataclass(frozen=True, repr=False)
class Credential:
    issuer: str
    client_id: str
    subject: str | None
    host_id: str
    tokens: Tokens | None = None
    revocation_token: str | None = None
    revocation_backlog: tuple[str, ...] = ()
    pending_grant: PendingGrant | None = None


def _default_directory() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        if not base.is_absolute():
            base = Path.home() / ".config"
    return base / "F1StratLab" / "chatgpt"


def connection_id_for(issuer: str, client_id: str) -> str:
    """Bind the opaque file name to the issuer and public client registration."""
    return hashlib.sha256(f"{issuer}\n{client_id}".encode()).hexdigest()


def _read_host_id(value: dict) -> str:
    host_id = value["host_id"]
    try:
        if isinstance(host_id, str) and host_id == UUID(host_id).urn:
            return host_id
    except ValueError:
        pass
    raise ValueError


def _read_staged_host_id(value: dict) -> str:
    if value.keys() != {"host_id"}:
        raise ValueError
    return _read_host_id(value)


class CredentialStore:
    """Keep registration records and rotating token sets in a user-owned directory."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory) if directory is not None else _default_directory()
        self._windows = _WindowsPermissions() if os.name == "nt" else None

    def _ensure_directory(self) -> None:
        path = self.directory
        checkout = Path(__file__).resolve().parents[2]
        if not path.is_absolute() or path.drive.startswith("\\\\"):
            raise CredentialError("ChatGPT credentials require a directory outside the checkout.")
        if self._windows is not None:
            for parent in reversed(path.parents):
                with suppress(FileNotFoundError):
                    if parent.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        raise CredentialError(
                            "ChatGPT credential ancestors cannot be reparse points."
                        )
        if (checkout / ".git").exists() and path.resolve().is_relative_to(checkout):
            raise CredentialError("ChatGPT credentials require a directory outside the checkout.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if self._windows is not None:
            self._windows.create_directory(path)
        else:
            path.mkdir(mode=0o700, exist_ok=True)
        self._check_permissions(path, directory=True)

    def _check_permissions(self, path: Path, *, directory: bool = False) -> None:
        info = path.lstat()
        correct_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
        reparse_point = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        if not correct_type or reparse_point or (not directory and info.st_nlink != 1):
            raise CredentialError(
                "ChatGPT credential paths must be regular private files and directories."
            )
        if self._windows is not None:
            self._windows.check(path, directory=directory)
        elif info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != (  # type: ignore[attr-defined]
            0o700 if directory else 0o600
        ):
            raise CredentialError(
                "ChatGPT credential paths must be accessible only to their owner."
            )

    @contextmanager
    def _lock(self, name: str) -> Iterator[None]:
        try:
            self._ensure_directory()
            lock_path = self.directory / f"{name}.lock"
            with suppress(FileExistsError):
                os.close(os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            self._check_permissions(lock_path)
            # Keep the lock file so all processes keep locking the same file.
            with FileLock(lock_path, timeout=30, mode=0o600, preserve_lock_file=True):
                yield
        except Timeout:
            raise CredentialError("The ChatGPT connection is busy. Try again.") from None
        except OSError:
            raise CredentialError(
                "Could not access the private ChatGPT credential store."
            ) from None

    def locked(self, connection_id: str) -> AbstractContextManager[None]:
        """Serialize reads and updates for a connection across processes."""
        if not isinstance(connection_id, str) or not _CONNECTION_ID.fullmatch(connection_id):
            raise CredentialError("Invalid ChatGPT connection ID.")
        return self._lock(connection_id)

    def ids(self) -> list[str]:
        """List opaque connection IDs without reading credentials."""
        try:
            self._ensure_directory()
            ids = {
                path.stem
                for path in self.directory.glob("*.json")
                if _CONNECTION_ID.fullmatch(path.stem)
            }
            staged_ids = set()
            for path in self.directory.glob(".pending-*.json-*"):
                match = _PENDING_CONNECTION.fullmatch(path.name)
                if match is not None:
                    staged_ids.add(match[1])
            for connection_id in sorted(staged_ids - ids):
                with self.locked(connection_id):
                    path = self.directory / f"{connection_id}.json"
                    host_id = self.host_id()
                    # The writer may have promoted the file while discovery waited for the lock.
                    if (
                        path.exists()
                        or self._recover(
                            path,
                            lambda value: _read_staged_credential(value, connection_id, host_id),
                        )
                        is not None
                    ):
                        ids.add(connection_id)
            return sorted(ids)
        except OSError:
            raise CredentialError("Could not list ChatGPT connections.") from None

    def host_id(self) -> str:
        """Return this installation's stable host ID, creating it once."""
        with self._lock("host"):
            path = self.directory / "host.json"
            host_id = self._read_record(
                path,
                _read_host_id,
                "Invalid ChatGPT host registration.",
                _read_staged_host_id,
            )
            if host_id is not None:
                return host_id
            host_id = uuid4().urn
            self._write_json(path, {"host_id": host_id})
            return host_id

    def selection(self) -> dict | None:
        """Read the local model preference under the same privacy rules as registrations."""
        with self._lock("selection"):
            return self._read_record(
                self.directory / "selection.json",
                lambda data: {
                    "connection_id": data["connection_id"],
                    "model": data["model"],
                    "effort": data.get("effort"),
                    "orchestrator_model": data.get("orchestrator_model"),
                    "orchestrator_effort": data.get("orchestrator_effort"),
                },
                "Invalid ChatGPT selection.",
            )

    def save_selection(self, selection: dict) -> None:
        """Save the user's explicit account and model choice, never the bearer."""
        from .plan_selection import PlanSelection

        validated = PlanSelection(**selection)
        with self._lock("selection"):
            self._write_json(self.directory / "selection.json", asdict(validated))

    def read(self, connection_id: str) -> Credential | None:
        """Read a connection record while holding its lock."""
        host_id = self.host_id()
        return self._read_record(
            self.directory / f"{connection_id}.json",
            lambda value: _read_credential(value, connection_id),
            "Invalid saved ChatGPT connection.",
            lambda value: _read_staged_credential(value, connection_id, host_id),
        )

    def write(self, connection_id: str, value: Credential) -> None:
        """Replace a connection record while holding its lock."""
        path = self.directory / f"{connection_id}.json"
        host_id = self.host_id()
        # A retry commits the previous stage before it can create a newer one.
        if (
            self._recover(path, lambda raw: _read_staged_credential(raw, connection_id, host_id))
            != value
        ):
            self._write_json(path, asdict(value))

    def _read_record(
        self,
        path: Path,
        decode: Callable[[dict], _Record],
        invalid_message: str,
        staged_decode: Callable[[dict], _Record] | None = None,
    ) -> _Record | None:
        recovered = self._recover(path, staged_decode or decode)
        if recovered is not None:
            return recovered
        try:
            self._check_permissions(path)
            return decode(_load_json(path))
        except FileNotFoundError:
            return None
        except _INVALID_RECORD:
            raise CredentialError(invalid_message) from None

    def _latest_pending(
        self, path: Path, decode: Callable[[dict], _Record]
    ) -> tuple[Path, _Record] | None:
        complete = []
        for candidate in self.directory.glob(f".pending-{path.name}-*"):
            self._check_permissions(candidate)
            try:
                record = decode(_load_json(candidate))
            except _INVALID_RECORD:
                candidate.unlink()
                continue
            complete.append((candidate.stat().st_mtime_ns, candidate, record))
        if not complete:
            return None
        complete.sort(key=lambda item: (item[0], item[1].name))
        _, selected, record = complete.pop()
        # Remove older stages before promotion so a later restart cannot replay one.
        for _, candidate, _ in complete:
            candidate.unlink()
        return selected, record

    def _recover(self, path: Path, decode: Callable[[dict], _Record]) -> _Record | None:
        pending = self._latest_pending(path, decode)
        if pending is None:
            return None
        candidate, record = pending
        with suppress(FileNotFoundError):
            self._check_permissions(path)
        try:
            with candidate.open("r+b") as stream:
                os.fsync(stream.fileno())
        except OSError:
            raise PendingWriteError(
                "Could not sync the staged private ChatGPT credential."
            ) from None
        self._commit(path, candidate)
        return record

    def _write_json(self, path: Path, data: dict) -> None:
        descriptor, name = tempfile.mkstemp(dir=self.directory, prefix=f".pending-{path.name}-")
        temporary = Path(name)
        complete = False
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                self._check_permissions(temporary)
                json.dump(data, stream, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
                complete = True
            self._commit(path, temporary)
        except OSError:
            if complete:
                raise PendingWriteError(
                    "Could not close the staged private ChatGPT credential."
                ) from None
            raise
        finally:
            if not complete:
                temporary.unlink(missing_ok=True)

    def _commit(self, path: Path, candidate: Path) -> None:
        try:
            self._sync_directory()
            os.replace(candidate, path)
            self._sync_directory()
        except OSError:
            raise PendingWriteError(
                "Could not commit the staged private ChatGPT credential."
            ) from None

    def _sync_directory(self) -> None:
        if os.name == "nt":
            return
        directory_fd = os.open(self.directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)


def _load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError
    return value


def _read_credential(value: dict, connection_id: str) -> Credential:
    issuer, client_id, subject = (value[key] for key in ("issuer", "client_id", "subject"))
    if not all(isinstance(item, str) and item for item in (issuer, client_id)):
        raise ValueError
    if connection_id_for(issuer, client_id) != connection_id:
        raise ValueError
    host_id = _read_host_id(value)
    raw_tokens = value["tokens"]
    tokens = None if raw_tokens is None else _read_tokens(raw_tokens)
    if subject is None:
        if tokens is not None:
            raise ValueError
    elif not isinstance(subject, str) or not subject:
        raise ValueError
    raw_grant = value.get("pending_grant")
    pending_grant = None if raw_grant is None else _read_pending_grant(raw_grant)
    revocation_token = value.get("revocation_token")
    if revocation_token is not None and (
        not isinstance(revocation_token, str)
        or not revocation_token
        or tokens is not None
        or pending_grant is not None
    ):
        raise ValueError
    backlog = value.get("revocation_backlog", [])
    if not isinstance(backlog, list) or not all(
        isinstance(token, str) and token for token in backlog
    ):
        raise ValueError
    return Credential(
        issuer, client_id, subject, host_id, tokens, revocation_token, tuple(backlog), pending_grant
    )


def _read_staged_credential(value: dict, connection_id: str, expected_host_id: str) -> Credential:
    current_fields = {
        "issuer",
        "client_id",
        "subject",
        "host_id",
        "tokens",
        "revocation_token",
        "revocation_backlog",
        "pending_grant",
    }
    if value.keys() != current_fields:
        raise ValueError
    raw_tokens = value["tokens"]
    if raw_tokens is not None and (
        not isinstance(raw_tokens, dict)
        or raw_tokens.keys()
        != {
            "access_token",
            "refresh_token",
            "id_token",
            "nonce",
            "expires_at",
            "scopes",
            "identity_pending",
        }
    ):
        raise ValueError
    raw_grant = value["pending_grant"]
    if raw_grant is not None and (
        not isinstance(raw_grant, dict)
        or raw_grant.keys() != {"nonce", "received_at", "response", "identity_pending"}
    ):
        raise ValueError
    credential = _read_credential(value, connection_id)
    if credential.host_id != expected_host_id:
        raise ValueError
    return credential


def _read_pending_grant(raw: object) -> PendingGrant:
    if not isinstance(raw, dict) or raw.get("identity_pending") is not True:
        raise ValueError
    nonce, received_at, response = (raw[key] for key in ("nonce", "received_at", "response"))
    if not isinstance(nonce, str) or not nonce:
        raise ValueError
    if type(received_at) not in (int, float) or not math.isfinite(received_at):
        raise ValueError
    if not isinstance(response, dict) or response.keys() != set(_GRANT_FIELDS):
        raise ValueError
    for field, value in response.items():
        expected_type = int if field == "expires_in" else str
        if value is not None and type(value) is not expected_type:
            raise ValueError
    return PendingGrant(nonce, float(received_at), response)


def _read_tokens(raw: dict) -> Tokens:
    if not isinstance(raw, dict):
        raise ValueError
    access, refresh, identity, nonce, expiry, scopes = (
        raw[key]
        for key in ("access_token", "refresh_token", "id_token", "nonce", "expires_at", "scopes")
    )
    if not all(isinstance(item, str) and item for item in (access, identity, nonce)):
        raise ValueError
    if refresh is not None and (not isinstance(refresh, str) or not refresh):
        raise ValueError
    if type(expiry) not in (int, float) or not math.isfinite(expiry):
        raise ValueError
    if not isinstance(scopes, list) or not all(
        isinstance(scope, str) and scope for scope in scopes
    ):
        raise ValueError
    identity_pending = raw.get("identity_pending", False)
    if type(identity_pending) is not bool:
        raise ValueError
    return Tokens(access, refresh, identity, nonce, float(expiry), tuple(scopes), identity_pending)


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _pointer = ctypes.c_void_p
    _descriptor_pointer = ctypes.POINTER(_pointer)
    _size_pointer = ctypes.POINTER(wintypes.DWORD)
    _owner_and_dacl = 0x00000005

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.DWORD),
            ("descriptor", _pointer),
            ("inheritable_handle", wintypes.BOOL),
        ]

    _advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        _pointer,
        wintypes.DWORD,
        _size_pointer,
    ]
    _advapi.ConvertSidToStringSidW.argtypes = [_pointer, ctypes.POINTER(wintypes.LPWSTR)]
    _advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        _descriptor_pointer,
        _size_pointer,
    ]
    _advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        _pointer,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.LPWSTR),
        _size_pointer,
    ]
    _advapi.GetFileSecurityW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        _pointer,
        wintypes.DWORD,
        _size_pointer,
    ]
    _kernel.CreateDirectoryW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_SecurityAttributes)]
    _kernel.LocalFree.argtypes = [_pointer]
    _kernel.LocalFree.restype = _pointer

    def _security_buffer(function, *arguments):
        size = wintypes.DWORD()
        function(*arguments, None, 0, ctypes.byref(size))
        if not size.value:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_string_buffer(size.value)
        if not function(*arguments, buffer, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return buffer

    def _descriptor_sddl(descriptor) -> str:
        result = wintypes.LPWSTR()
        if not _advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, _owner_and_dacl, ctypes.byref(result), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return result.value
        finally:
            _kernel.LocalFree(result)

    class _WindowsPermissions:
        """Create a protected DACL before putting any credentials on disk."""

        def __init__(self) -> None:
            self._sddl: str | None = None
            self._expected: str | None = None

        @contextmanager
        def _descriptor(self):
            if self._sddl is None:
                # -4 is the Win32 GetCurrentProcessToken pseudo-handle. TokenUser
                # begins with the address of the SID for the process user.
                user = _security_buffer(_advapi.GetTokenInformation, wintypes.HANDLE(-4), 1)
                sid = ctypes.cast(user, _descriptor_pointer).contents
                result = wintypes.LPWSTR()
                if not _advapi.ConvertSidToStringSidW(sid, ctypes.byref(result)):
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    self._sddl = f"O:{result.value}D:P(A;OICI;FA;;;{result.value})"
                finally:
                    _kernel.LocalFree(result)
            descriptor = _pointer()
            if not _advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                self._sddl, 1, ctypes.byref(descriptor), None
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                yield descriptor
            finally:
                _kernel.LocalFree(descriptor)

        def create_directory(self, path: Path) -> None:
            if path.exists():
                return
            with self._descriptor() as descriptor:
                attributes = _SecurityAttributes(
                    ctypes.sizeof(_SecurityAttributes), descriptor, False
                )
                if not _kernel.CreateDirectoryW(str(path), ctypes.byref(attributes)):
                    error = ctypes.get_last_error()
                    if error != 183:  # Another process created the directory.
                        raise ctypes.WinError(error)

        def check(self, path: Path, *, directory: bool) -> None:
            if self._expected is None:
                with self._descriptor() as descriptor:
                    self._expected = _descriptor_sddl(descriptor)
            owner, ace = self._expected.split("D:P", 1)
            actual = _descriptor_sddl(
                _security_buffer(_advapi.GetFileSecurityW, str(path), _owner_and_dacl)
            )
            # Windows adds the auto-inherited flags when materializing the ACL.
            if directory:
                allowed = {f"{owner}D:P{ace}", f"{owner}D:PAI{ace}"}
            else:
                inherited = ace.replace(";OICI;", ";ID;")
                allowed = {
                    f"{owner}D:AI{inherited}",
                    f"{owner}D:{inherited}",
                    f"{owner}D:{ace.replace(';OICI;', ';;')}",
                }
            if actual not in allowed:
                raise CredentialError("ChatGPT credential paths must have a user-only Windows ACL.")
