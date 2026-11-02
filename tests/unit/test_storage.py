from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sagebox import paths
from sagebox.db import Database
from sagebox.db.database import migration_files


def test_data_dir_follows_the_override(tmp_data_dir: Path) -> None:
    assert paths.data_dir() == tmp_data_dir
    assert tmp_data_dir.is_dir()
    assert paths.database_path() == tmp_data_dir / "sagebox.db"
    assert paths.copilot_home().parent == tmp_data_dir


def test_migrations_are_numbered_without_gaps() -> None:
    numbers = [n for n, _ in migration_files()]
    assert numbers == list(range(1, len(numbers) + 1))


def test_database_applies_every_migration(db: Database) -> None:
    assert db.version == len(migration_files())
    with db.connect() as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"routers", "settings", "chat_sessions", "chat_messages", "change_requests", "change_events", "views"} <= tables
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_migrating_twice_changes_nothing(db: Database) -> None:
    before = db.version
    assert db.migrate() == before
    assert Database(db.path).version == before


def test_transaction_rolls_back_on_error(db: Database) -> None:
    with pytest.raises(RuntimeError), db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('a', '1')")
        raise RuntimeError("boom")
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM settings").fetchone()[0] == 0


def test_transaction_commits_on_success(db: Database) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('a', '1')")
    with db.connect() as conn:
        assert conn.execute("SELECT value FROM settings WHERE key = 'a'").fetchone()[0] == "1"


def test_foreign_keys_are_enforced(db: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), db.transaction() as conn:
        conn.execute("INSERT INTO chat_messages (session_id, role, content, created_at) VALUES ('missing', 'user', 'hi', 'now')")
