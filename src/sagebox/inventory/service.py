"""Saved routers: SQLite for the record, the OS keychain for the password."""

from __future__ import annotations

import json
import sqlite3
import uuid

from sagebox.db import Database, utcnow_iso
from sagebox.inventory.models import Router, RouterCreate, RouterUpdate
from sagebox.secrets import SecretStore, router_password_name


class RouterNotFound(LookupError):
    """No saved router has that id or title."""


class DuplicateTitle(ValueError):
    """Another saved router already has that title (titles are unique, ignoring case)."""


class InventoryService:
    def __init__(self, db: Database, secrets: SecretStore) -> None:
        self._db = db
        self._secrets = secrets

    def _to_router(self, row: sqlite3.Row) -> Router:
        return Router(
            id=row["id"],
            title=row["title"],
            host=row["host"],
            port=row["port"],
            username=row["username"],
            tags=json.loads(row["tags"]),
            region=row["region"],
            notes=row["notes"],
            host_key_fingerprint=row["host_key_fingerprint"],
            has_password=bool(self._secrets.get(router_password_name(row["id"]))),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list(self) -> list[Router]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM routers ORDER BY title COLLATE NOCASE").fetchall()
        return [self._to_router(row) for row in rows]

    def get(self, router_id: str) -> Router:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM routers WHERE id = ?", (router_id,)).fetchone()
        if row is None:
            raise RouterNotFound(f"No router with id {router_id!r}.")
        return self._to_router(row)

    def find(self, ref: str) -> Router:
        """Resolve an id or a title (ignoring case), the way mikrotik-mcp resolves a device title."""
        ref = ref.strip()
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM routers WHERE id = ? OR title = ? COLLATE NOCASE", (ref, ref)).fetchone()
        if row is None:
            titles = ", ".join(r.title for r in self.list()) or "none saved"
            raise RouterNotFound(f"Unknown router {ref!r}. Saved routers: {titles}.")
        return self._to_router(row)

    def create(self, data: RouterCreate) -> Router:
        router_id = str(uuid.uuid4())
        now = utcnow_iso()
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    "INSERT INTO routers (id, title, host, port, username, tags, region, notes, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        router_id,
                        data.title,
                        data.host,
                        data.port,
                        data.username,
                        json.dumps(data.tags),
                        data.region,
                        data.notes,
                        now,
                        now,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicateTitle(f"A router titled {data.title!r} already exists.") from exc
        if data.password:
            self._secrets.set(router_password_name(router_id), data.password)
        return self.get(router_id)

    def update(self, router_id: str, data: RouterUpdate) -> Router:
        current = self.get(router_id)
        changes = data.model_dump(exclude_unset=True, exclude={"password"})
        if changes:
            merged = {**current.model_dump(), **changes}
            # A different address is a different device, so the pinned SSH host key no longer applies.
            address_changed = merged["host"] != current.host or merged["port"] != current.port
            try:
                with self._db.transaction() as conn:
                    conn.execute(
                        "UPDATE routers SET title = ?, host = ?, port = ?, username = ?, tags = ?, region = ?, notes = ?, "
                        "updated_at = ? WHERE id = ?",
                        (
                            merged["title"],
                            merged["host"],
                            merged["port"],
                            merged["username"],
                            json.dumps(merged["tags"]),
                            merged["region"],
                            merged["notes"],
                            utcnow_iso(),
                            router_id,
                        ),
                    )
                    if address_changed:
                        conn.execute("UPDATE routers SET host_key_fingerprint = NULL WHERE id = ?", (router_id,))
            except sqlite3.IntegrityError as exc:
                raise DuplicateTitle(f"A router titled {merged['title']!r} already exists.") from exc
        if data.password is not None:
            if data.password:
                self._secrets.set(router_password_name(router_id), data.password)
            else:
                self._secrets.delete(router_password_name(router_id))
        return self.get(router_id)

    def delete(self, router_id: str) -> None:
        self.get(router_id)
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM routers WHERE id = ?", (router_id,))
        self._secrets.delete(router_password_name(router_id))

    def password(self, router_id: str) -> str:
        """The saved password, for opening a session. Never goes into an API response."""
        return self._secrets.get(router_password_name(router_id)) or ""

    def set_host_key(self, router_id: str, fingerprint: str | None) -> None:
        """Pin (or clear) the SSH host key fingerprint, as ``SHA256:...``."""
        self.get(router_id)
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE routers SET host_key_fingerprint = ?, updated_at = ? WHERE id = ?",
                (fingerprint, utcnow_iso(), router_id),
            )
