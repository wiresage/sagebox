"""The owner's prompts: what they add to the assistant's instructions, and the shipped defaults.

SageBox's own instructions (untrusted router data, secrets, approval before changes) are files in ``prompts/`` and are not stored
here: nothing the owner writes replaces or removes them, and the server enforces approval whatever the model is told. What is
stored here comes after them.

* A *system* prompt is part of the system prompt of every chat.
* A *pre-prompt* is given to the assistant once, at the start of a chat.

A chat keeps what it started with (``Instructions``), so a change takes effect in new chats.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from sagebox.db import Database
from sagebox.db.database import utcnow_iso

Kind = Literal["system", "pre"]
KINDS: tuple[Kind, ...] = ("system", "pre")
MAX_TITLE = 80
MAX_BODY = 4000
MAX_PROMPTS = 30

_DIR = Path(__file__).parent / "prompts" / "defaults"


@dataclass(frozen=True)
class Default:
    key: str
    kind: Kind
    title: str
    file: str

    @property
    def body(self) -> str:
        return (_DIR / self.file).read_text(encoding="utf-8").strip()


DEFAULTS = (
    Default("show-on-screen", "system", "Show things on screen", "show_on_screen.md"),
    Default("which-router", "pre", "Which router is meant", "which_router.md"),
)
_BY_KEY = {d.key: d for d in DEFAULTS}


class PromptNotFound(LookupError):
    pass


class PromptRefused(ValueError):
    pass


@dataclass(frozen=True)
class Instructions:
    """The texts of the enabled prompts, in order."""

    system: tuple[str, ...] = ()
    pre: tuple[str, ...] = ()

    def to_json(self) -> str:
        return json.dumps({"system": list(self.system), "pre": list(self.pre)})

    @classmethod
    def from_json(cls, text: str) -> Instructions:
        data = json.loads(text)
        return cls(tuple(data.get("system", [])), tuple(data.get("pre", [])))


def _clean(title: str, body: str) -> tuple[str, str]:
    title, body = " ".join(title.split()), body.strip()
    if not title or not body:
        raise PromptRefused("A prompt needs a title and a text.")
    if len(title) > MAX_TITLE:
        raise PromptRefused(f"The title is longer than {MAX_TITLE} characters.")
    if len(body) > MAX_BODY:
        raise PromptRefused(f"The text is longer than {MAX_BODY} characters.")
    return title, body


class PromptService:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._seed()

    def _seed(self) -> None:
        with self._db.transaction() as conn:
            for default in DEFAULTS:
                conn.execute(
                    "INSERT OR IGNORE INTO prompts (id, kind, default_key, enabled, position, updated_at) "
                    "VALUES (?, ?, ?, 1, (SELECT COALESCE(MAX(position), 0) + 1 FROM prompts), ?)",
                    (default.key, default.kind, default.key, utcnow_iso()),
                )

    def every(self) -> list[dict[str, Any]]:
        """Every prompt with its text in effect, system prompts first, each kind in the owner's order."""
        with self._db.connect() as conn:
            rows = conn.execute("SELECT * FROM prompts ORDER BY kind = 'pre', position, id").fetchall()
        found = []
        for row in rows:
            default = _BY_KEY.get(row["default_key"]) if row["default_key"] else None
            if row["default_key"] and default is None:
                continue  # a default a newer release removed
            found.append(
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "title": row["title"] if row["title"] is not None else (default.title if default else ""),
                    "body": row["body"] if row["body"] is not None else (default.body if default else ""),
                    "enabled": bool(row["enabled"]),
                    "default": default is not None,
                    "edited": default is not None and (row["title"] is not None or row["body"] is not None),
                }
            )
        return found

    def get(self, prompt_id: str) -> dict[str, Any]:
        for prompt in self.every():
            if prompt["id"] == prompt_id:
                return prompt
        raise PromptNotFound(f"There is no prompt {prompt_id!r}.")

    def add(self, kind: str, title: str, body: str) -> dict[str, Any]:
        if kind not in KINDS:
            raise PromptRefused("A prompt is a system prompt or a pre-prompt.")
        title, body = _clean(title, body)
        if len(self.every()) >= MAX_PROMPTS:
            raise PromptRefused(f"There are {MAX_PROMPTS} prompts already. Delete one first.")
        prompt_id = uuid.uuid4().hex[:12]
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO prompts (id, kind, title, body, enabled, position, updated_at) "
                "VALUES (?, ?, ?, ?, 1, (SELECT COALESCE(MAX(position), 0) + 1 FROM prompts), ?)",
                (prompt_id, kind, title, body, utcnow_iso()),
            )
        return self.get(prompt_id)

    def update(
        self, prompt_id: str, *, title: str | None = None, body: str | None = None, enabled: bool | None = None
    ) -> dict[str, Any]:
        current = self.get(prompt_id)
        stored_title: str | None
        stored_body: str | None
        stored_title, stored_body = None, None
        if title is not None or body is not None:
            stored_title, stored_body = _clean(
                current["title"] if title is None else title, current["body"] if body is None else body
            )
        default = _BY_KEY.get(prompt_id) if current["default"] else None
        with self._db.transaction() as conn:
            if stored_title is not None:
                # The shipped text is stored as NULL, so that it keeps following new releases.
                conn.execute(
                    "UPDATE prompts SET title = ?, body = ?, updated_at = ? WHERE id = ?",
                    (
                        None if default and stored_title == default.title else stored_title,
                        None if default and stored_body == default.body else stored_body,
                        utcnow_iso(),
                        prompt_id,
                    ),
                )
            if enabled is not None:
                conn.execute(
                    "UPDATE prompts SET enabled = ?, updated_at = ? WHERE id = ?", (int(enabled), utcnow_iso(), prompt_id)
                )
        return self.get(prompt_id)

    def reset(self, prompt_id: str) -> dict[str, Any]:
        """A shipped default back to its text, switched on."""
        if not self.get(prompt_id)["default"]:
            raise PromptRefused("Only a shipped default can be reset.")
        with self._db.transaction() as conn:
            conn.execute(
                "UPDATE prompts SET title = NULL, body = NULL, enabled = 1, updated_at = ? WHERE id = ?",
                (utcnow_iso(), prompt_id),
            )
        return self.get(prompt_id)

    def delete(self, prompt_id: str) -> None:
        if self.get(prompt_id)["default"]:
            raise PromptRefused("A shipped default cannot be deleted. Switch it off instead.")
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,))

    def reorder(self, kind: str, ids: list[str]) -> None:
        """The prompts of one kind in a new order. ``ids`` must name exactly those."""
        present = [p["id"] for p in self.every() if p["kind"] == kind]
        if sorted(ids) != sorted(present):
            raise PromptRefused("The new order must name every prompt of that kind once.")
        with self._db.transaction() as conn:
            for position, prompt_id in enumerate(ids, start=1):
                conn.execute("UPDATE prompts SET position = ?, updated_at = ? WHERE id = ?", (position, utcnow_iso(), prompt_id))

    def current(self) -> Instructions:
        enabled = [p for p in self.every() if p["enabled"]]
        return Instructions(
            tuple(p["body"] for p in enabled if p["kind"] == "system"),
            tuple(p["body"] for p in enabled if p["kind"] == "pre"),
        )
