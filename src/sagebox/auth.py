"""Signing in to a SageBox server: the owner's password, login sessions and the limit on login attempts.

Only server mode (``sagebox serve --host ...``) uses this. There is one person, the owner. The tables and the session already carry
a user id, so that more users later would add rows and not a new design.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from sagebox.db import Database
from sagebox.db.database import utcnow_iso

OWNER = "owner"
MIN_PASSWORD_CHARS = 12
MAX_PASSWORD_CHARS = 1000

# scrypt with 32 MiB per try (OWASP's N=2^15, r=8, p=3).
_N, _R, _P = 2**15, 8, 3
_MAXMEM = 64 * 1024 * 1024
_KEY_BYTES = 32


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=_KEY_BYTES)


def hash_password(password: str) -> str:
    if not MIN_PASSWORD_CHARS <= len(password) <= MAX_PASSWORD_CHARS:
        raise ValueError(f"The password must be {MIN_PASSWORD_CHARS} to {MAX_PASSWORD_CHARS} characters long.")
    salt = secrets.token_bytes(16)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(_derive(password, salt, _N, _R, _P))}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        derived = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(derived, base64.b64decode(expected))
    except (ValueError, OverflowError):
        return False


class PasswordStore:
    """The hash that ``sagebox set-password`` saved. A mounted password file, when there is one, is used instead."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (OWNER,)).fetchone()
        return None if row is None else str(row["password_hash"])

    def set(self, password: str) -> None:
        hashed = hash_password(password)
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO users (id, password_hash, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET password_hash = excluded.password_hash, updated_at = excluded.updated_at",
                (OWNER, hashed, utcnow_iso()),
            )


class LoginLimiter:
    """At most ``per_client`` tries a minute from one address, and ``total`` in a quarter of an hour from all of them.

    A try is counted before the password is looked at, so parallel requests cannot slip past the limit.
    """

    def __init__(
        self,
        *,
        per_client: int = 5,
        window: float = 60.0,
        total: int = 30,
        total_window: float = 900.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_client, self._window = per_client, window
        self._total, self._total_window = total, total_window
        self._clock = clock
        self._tries: deque[tuple[float, str]] = deque()
        self._lock = threading.Lock()

    def attempt(self, client: str) -> int:
        """Count one try. Returns 0 when it may go ahead, otherwise the seconds to wait."""
        with self._lock:
            now = self._clock()
            while self._tries and now - self._tries[0][0] >= self._total_window:
                self._tries.popleft()
            own = [at for at, who in self._tries if who == client and now - at < self._window]
            if len(own) >= self._per_client:
                return int(self._window - (now - own[0])) + 1
            if len(self._tries) >= self._total:
                return int(self._total_window - (now - self._tries[0][0])) + 1
            self._tries.append((now, client))
            return 0

    def succeeded(self, client: str) -> None:
        with self._lock:
            self._tries = deque((at, who) for at, who in self._tries if who != client)


@dataclass
class _Session:
    user: str
    created: float
    seen: float


@dataclass
class Sessions:
    """Login sessions, kept in memory: a restart signs everybody out. Only the hash of a token is kept."""

    idle_seconds: float = 12 * 3600
    max_seconds: float = 7 * 24 * 3600
    clock: Callable[[], float] = time.monotonic
    _items: dict[str, _Session] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def create(self, user: str = OWNER) -> str:
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self._lock:
            self._items = {k: s for k, s in self._items.items() if not self._expired(s, now)}
            self._items[self._key(token)] = _Session(user, now, now)
        return token

    def _expired(self, session: _Session, now: float) -> bool:
        return now - session.seen > self.idle_seconds or now - session.created > self.max_seconds

    def user(self, token: str, *, touch: bool = True) -> str | None:
        """Who the token belongs to, or None when it is unknown, signed out or too old."""
        if not token:
            return None
        key = self._key(token)
        now = self.clock()
        with self._lock:
            session = self._items.get(key)
            if session is None:
                return None
            if self._expired(session, now):
                del self._items[key]
                return None
            if touch:
                session.seen = now
            return session.user

    def revoke(self, token: str) -> None:
        with self._lock:
            self._items.pop(self._key(token), None)


class NoPassword(ValueError):
    """There is no way to tell the owner from a stranger, so the server must not start."""


@dataclass
class Authenticator:
    """The owner's password and the sessions of a running server."""

    password_hash: Callable[[], str | None]
    sessions: Sessions = field(default_factory=Sessions)
    limiter: LoginLimiter = field(default_factory=LoginLimiter)
    _verifying: asyncio.Lock = field(default_factory=asyncio.Lock)

    @classmethod
    def create(cls, db: Database, password: str | None) -> Authenticator:
        """``password`` is the content of the mounted password file; without it the saved hash is used."""
        if password is not None:
            hashed = hash_password(password)
            return cls(lambda: hashed)
        store = PasswordStore(db)
        if store.get() is None:
            raise NoPassword(
                "There is no password, so nobody could sign in. Mount one and point SAGEBOX_PASSWORD_FILE at it, or set one "
                "with: sagebox set-password"
            )
        return cls(store.get)

    async def check(self, password: str) -> bool:
        """One check at a time: each needs 32 MiB, and parallel requests must not be able to use up the memory."""
        stored = self.password_hash()
        if stored is None:
            return False
        async with self._verifying:
            return await asyncio.to_thread(verify_password, password, stored)
