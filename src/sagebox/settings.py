"""User settings, kept as JSON values in the ``settings`` table. No secrets here (those go to the keychain)."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from sagebox.db import Database


class Settings(BaseModel):
    theme: Literal["system", "light", "dark"] = "system"
    #: How long a change stays in RouterOS Safe Mode before it is reverted when nobody decides.
    safe_mode_seconds: int = Field(default=120, ge=30, le=900)
    #: Refuse to apply a script whose check found warnings, not only errors.
    strict_script_check: bool = False


class SettingsStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self) -> Settings:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        stored: dict[str, Any] = {}
        for row in rows:
            try:
                stored[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                continue
        known = {k: v for k, v in stored.items() if k in Settings.model_fields}
        try:
            return Settings(**known)
        except ValueError:
            return Settings()  # a corrupted value falls back to the defaults rather than breaking the app

    def update(self, patch: dict[str, Any]) -> Settings:
        merged = {**self.get().model_dump(), **{k: v for k, v in patch.items() if k in Settings.model_fields}}
        validated = Settings(**merged)  # raises ValidationError for a bad value before anything is written
        with self._db.transaction() as conn:
            for key, value in validated.model_dump().items():
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(value)),
                )
        return validated
