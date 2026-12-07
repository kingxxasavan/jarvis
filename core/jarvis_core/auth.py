"""Password, TOTP, sessions, login lockout and the secrets.toml writer."""
from __future__ import annotations

import contextlib
import hmac
import os
import secrets as pysecrets
import tempfile
import tomllib
from collections import deque
from collections.abc import Callable
from pathlib import Path

import pyotp
import tomli_w
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request

SESSION_TTL_S = 12 * 3600
IP_FAILURES, IP_WINDOW_S = 5, 15 * 60
GLOBAL_FAILURES, GLOBAL_WINDOW_S = 20, 3600
LOOPBACK = {"127.0.0.1", "::1"}

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    if not stored_hash:
        return False
    try:
        return _hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


class TotpGuard:
    """TOTP check with replay protection: a code at or before the last accepted step is refused."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._last: dict[str, int] = {}

    def check(self, seed: str | None, code: str) -> bool:
        code = code.strip().replace(" ", "")
        if not seed or not code:
            return False
        totp = pyotp.TOTP(seed)
        step = int(self._clock() // totp.interval)
        match = None
        for s in (step - 1, step, step + 1):  # always scan all three: constant work
            if hmac.compare_digest(totp.at(s * totp.interval).encode(), code.encode()):
                match = s
        if match is None or match <= self._last.get(seed, -1):
            return False
        self._last[seed] = match
        return True


def client_ip(request: Request) -> str:
    """Peer address; behind the Caddy proxy on loopback, the last X-Forwarded-For entry."""
    peer = request.client.host if request.client else ""
    if peer in LOOPBACK:
        xff = request.headers.get("x-forwarded-for", "")
        last = xff.split(",")[-1].strip()
        if last:
            return last
    return peer


class SessionStore:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._sessions: dict[str, float] = {}

    def create(self) -> str:
        now = self._clock()
        self._sessions = {t: e for t, e in self._sessions.items() if e > now}
        token = pysecrets.token_urlsafe(32)
        self._sessions[token] = now + SESSION_TTL_S
        return token

    def valid(self, token: str | None) -> bool:
        expiry = self._sessions.get(token or "")
        if expiry is None:
            return False
        if expiry <= self._clock():
            del self._sessions[token]  # type: ignore[arg-type]
            return False
        return True

    def delete(self, token: str | None) -> None:
        self._sessions.pop(token or "", None)


class LoginLimiter:
    """5 failures per client IP in 15 min, 20 failures overall in an hour."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._by_ip: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()

    def _prune(self) -> None:
        now = self._clock()
        while self._all and now - self._all[0] >= GLOBAL_WINDOW_S:
            self._all.popleft()
        for ip in list(self._by_ip):
            q = self._by_ip[ip]
            while q and now - q[0] >= IP_WINDOW_S:
                q.popleft()
            if not q:
                del self._by_ip[ip]

    def global_locked(self) -> bool:
        self._prune()
        return len(self._all) >= GLOBAL_FAILURES

    def locked(self, ip: str) -> bool:
        self._prune()
        return len(self._by_ip.get(ip, ())) >= IP_FAILURES or len(self._all) >= GLOBAL_FAILURES

    def fail(self, ip: str) -> None:
        now = self._clock()
        self._by_ip.setdefault(ip, deque()).append(now)
        self._all.append(now)

    def clear(self, ip: str) -> None:
        self._by_ip.pop(ip, None)  # the global tally deliberately keeps those failures


def update_secrets_file(path: Path, changes: dict) -> None:
    """Read-modify-write secrets.toml, mode 600. A dict value (device_keys) is merged key by key;
    anything else replaces the existing entry. Everything not named in `changes` is kept."""
    path = Path(path)
    data: dict = {}
    if path.exists():
        with open(path, "rb") as f:
            data = tomllib.load(f)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key] = {**data[key], **value}
        else:
            data[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")  # created mode 600
    try:
        with os.fdopen(fd, "wb") as f:
            tomli_w.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        with contextlib.suppress(OSError, NotImplementedError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _fsync_dir(directory: Path) -> None:
    """Make the rename durable where the platform allows opening a directory."""
    if os.name == "nt":
        return
    with contextlib.suppress(OSError):
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
