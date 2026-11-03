"""SQLite access and numbered migrations.

Every operation opens its own short-lived connection, so the web server's worker threads never share one. WAL mode is set
once and persists in the file. Migrations are the ``NNNN_name.sql`` files in ``migrations/``; the applied number is kept in
``PRAGMA user_version``. Never edit an applied migration: add a new one.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

_MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def utcnow_precise() -> str:
    """With microseconds, for rows that are sorted by when they happened (chats, change events)."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def migration_files() -> list[tuple[int, str]]:
    """The migrations as (number, SQL), in order."""
    found: list[tuple[int, str]] = []
    for entry in (resources.files("sagebox.db") / "migrations").iterdir():
        match = _MIGRATION_NAME.match(entry.name)
        if match:
            found.append((int(match.group(1)), entry.read_text(encoding="utf-8")))
    found.sort()
    numbers = [n for n, _ in found]
    if numbers != list(range(1, len(numbers) + 1)):
        raise RuntimeError(f"migrations must be numbered 0001, 0002, ... without gaps (found {numbers})")
    return found


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self.version = self.migrate()

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """A connection in autocommit mode, closed on exit."""
        conn = self._open()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """A connection inside one write transaction: committed on success, rolled back on any error."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            else:
                conn.execute("COMMIT")

    def migrate(self) -> int:
        """Apply the migrations that are not applied yet and return the schema version."""
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            current = int(conn.execute("PRAGMA user_version").fetchone()[0])
            for number, sql in migration_files():
                if number <= current:
                    continue
                conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
                current = number
            return current
