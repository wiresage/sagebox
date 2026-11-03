"""The change engine: propose, check, wait for a person, apply inside Safe Mode, keep or revert, and remember.

Nothing here is reachable by the model except ``propose``. Approval needs the one-time nonce issued with the card and the SHA-256
of the exact commands, and only the HTTP route for the UI calls it. An approved change is uploaded to the router and run with
``/import`` inside RouterOS Safe Mode; the console stays open, so a person can look at the result and keep it, and anything
nobody keeps is reverted by RouterOS itself: by the person, by the timer, or because SageBox stopped (docs/architecture.md, 9).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any

from sagebox.changes.models import LIVE, Change, ChangeStatus
from sagebox.changes.policy import assess, check_shape
from sagebox.connections import ConnectionManager
from sagebox.db import Database
from sagebox.db.database import utcnow_precise
from sagebox.inventory import InventoryService
from sagebox.routeros.api import SafeModeLike
from sagebox.routeros.errors import RouterOSError
from sagebox.routeros.importer import import_file_name
from sagebox.routeros.session import normalise_script
from sagebox.secrets.redaction import Redactor
from sagebox.settings import SettingsStore

log = logging.getLogger(__name__)

CONFIRM_PHRASE = "I understand"
_OUTPUT_CHARS = 20_000


class ChangeNotFound(LookupError):
    pass


class ChangeError(Exception):
    """A request the engine refuses, with a stable ``code`` for the API and a message for the person."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class InvalidProposal(Exception):
    """The proposal was recorded as ``invalid``: a check refused it. ``change.findings`` says why."""

    def __init__(self, change: Change) -> None:
        super().__init__("The change was refused by the checks.")
        self.change = change


@dataclass
class _Held:
    shell: SafeModeLike
    deadline: float
    timer: threading.Timer


class ChangeService:
    def __init__(
        self,
        *,
        db: Database,
        inventory: InventoryService,
        connections: ConnectionManager,
        settings: SettingsStore,
        redactor: Redactor,
    ) -> None:
        self._db = db
        self._inventory = inventory
        self._connections = connections
        self._settings = settings
        self._redactor = redactor
        self._nonces: dict[str, str] = {}
        self._held: dict[str, _Held] = {}
        self._locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self._apply_threads: dict[str, threading.Thread] = {}
        self._recover()

    # Proposing -------------------------------------------------------------------------------------------------------

    def propose(
        self,
        *,
        router_ref: str,
        title: str,
        commands: str,
        summary: str = "",
        source: str = "agent",
        session_id: str | None = None,
    ) -> Change:
        """Check a script and record it as ``pending``. Raises ``InvalidProposal`` (recorded as ``invalid``) when a check refuses it."""
        router = self._inventory.find(router_ref)
        script = normalise_script(commands) if commands.strip() else ""
        findings: dict[str, Any] = {"script": [], "router": None, "refused": [], "unresolved": []}

        problem = check_shape(script)
        if problem:
            findings["refused"] = [{"line": 0, "command": "", "reason": problem}]
        else:
            assessment = assess(script)
            findings["script"] = [f.to_dict() for f in assessment.findings]
            findings["refused"] = [r.to_dict() for r in assessment.refusals]
            findings["unresolved"] = assessment.unresolved
            if not assessment.blocked:
                findings["router"] = self._router_check(router.id, script)

        router_check = findings["router"]
        invalid = (
            bool(findings["refused"])
            or any(f["severity"] == "error" for f in findings["script"])
            or (router_check is not None and not router_check["ok"])
        )
        change = self._insert(
            router_id=router.id,
            session_id=self._known_chat(session_id),
            title=" ".join(title.split())[:120] or "Change",
            summary=summary.strip()[:1000],
            commands=script,
            findings=findings,
            source=source,
            status=ChangeStatus.INVALID if invalid else ChangeStatus.PENDING,
        )
        if invalid:
            raise InvalidProposal(change)
        return change

    def _known_chat(self, session_id: str | None) -> str | None:
        """The chat a change came from, if it is stored; a change never fails because its chat is not."""
        if session_id is None:
            return None
        with self._db.connect() as conn:
            found = conn.execute("SELECT 1 FROM chat_sessions WHERE id = ?", (session_id,)).fetchone()
        return session_id if found else None

    def _router_check(self, router_id: str, script: str) -> dict[str, Any]:
        """The router's own answer (``/import ... dry-run``): bad command or parameter names. Not blocking when it is unavailable."""
        try:
            report = self._connections.get(router_id).check_script(script)
        except (RouterOSError, OSError) as exc:
            return {"ok": True, "available": False, "message": f"The router could not check the script: {exc}", "problems": []}
        return {"ok": report.ok, "available": True, "message": report.summary(), "problems": [asdict(p) for p in report.problems]}

    # Reading ---------------------------------------------------------------------------------------------------------

    def get(self, change_id: str) -> Change:
        with self._db.connect() as conn:
            row = conn.execute(_SELECT + " WHERE c.id = ?", (change_id,)).fetchone()
            if row is None:
                raise ChangeNotFound(f"There is no change {change_id!r}.")
            events = conn.execute(
                "SELECT at, kind, detail FROM change_events WHERE change_id = ? ORDER BY id", (change_id,)
            ).fetchall()
        change = self._change(row)
        change.events = [dict(e) for e in events]
        return change

    def summaries(self, router_id: str | None = None, *, include_invalid: bool = False, limit: int = 100) -> list[Change]:
        query = _SELECT
        params: list[Any] = []
        clauses = []
        if router_id:
            clauses.append("c.router_id = ?")
            params.append(router_id)
        if not include_invalid:
            clauses.append("c.status != 'invalid'")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with self._db.connect() as conn:
            rows = conn.execute(query + " ORDER BY c.created_at DESC, c.rowid DESC LIMIT ?", (*params, limit)).fetchall()
        return [self._change(row) for row in rows]

    def issue_nonce(self, change_id: str) -> str:
        """A one-time value that goes with the card. A newer card replaces it, so only the card on screen can approve."""
        change = self.get(change_id)
        if change.status is not ChangeStatus.PENDING:
            raise ChangeError("not_pending", f"This change is {change.status.value}; there is nothing to approve.")
        nonce = secrets.token_urlsafe(24)
        self._nonces[change_id] = nonce
        return nonce

    # Deciding --------------------------------------------------------------------------------------------------------

    def approve(self, change_id: str, *, nonce: str, sha256: str, confirmation: str | None = None) -> Change:
        with self._locks[change_id]:
            change = self.get(change_id)
            if change.status is not ChangeStatus.PENDING:
                raise ChangeError("not_pending", f"This change is {change.status.value}, not waiting for a decision.")
            expected = self._nonces.get(change_id)
            if not expected or not hmac.compare_digest(expected, nonce):
                raise ChangeError(
                    "stale_card", "This card is out of date. Reload it and read the commands again before approving."
                )
            actual = hashlib.sha256(change.commands.encode("utf-8")).hexdigest()
            if not (hmac.compare_digest(actual, change.commands_sha256) and hmac.compare_digest(actual, sha256)):
                raise ChangeError("hash_mismatch", "The commands do not match what was approved. Nothing was applied.")
            if change.needs_confirmation and (confirmation or "").strip().casefold() != CONFIRM_PHRASE.casefold():
                raise ChangeError(
                    "confirmation_required", f"Type '{CONFIRM_PHRASE}' to approve commands that could not be checked."
                )
            busy = [c for c in self.summaries(change.router_id) if c.id != change_id and c.status in LIVE]
            if busy:
                raise ChangeError(
                    "router_busy", f"'{busy[0].title}' is still being applied or waits for a decision on this router."
                )
            del self._nonces[change_id]
            self._transition(change_id, ChangeStatus.APPROVED, "approved", "Approved at this computer.")
        thread = threading.Thread(target=self._apply, args=(change_id,), name=f"apply-{change_id[:6]}", daemon=True)
        self._apply_threads[change_id] = thread
        thread.start()
        return self.get(change_id)

    def reject(self, change_id: str) -> Change:
        with self._locks[change_id]:
            change = self.get(change_id)
            if change.status is not ChangeStatus.PENDING:
                raise ChangeError("not_pending", f"This change is {change.status.value}, not waiting for a decision.")
            self._nonces.pop(change_id, None)
            self._transition(
                change_id, ChangeStatus.REJECTED, "rejected", "Rejected at this computer. Nothing was sent to the router."
            )
        return self.get(change_id)

    def keep(self, change_id: str) -> Change:
        with self._locks[change_id]:
            held = self._take_held(change_id)
            try:
                held.shell.commit()
            except Exception as exc:
                log.warning("commit failed: %r", exc)
                with contextlib.suppress(Exception):
                    held.shell.rollback()
                self._transition(
                    change_id,
                    ChangeStatus.ROLLED_BACK,
                    "rolled_back",
                    f"Keeping failed ({type(exc).__name__}); RouterOS reverted the change.",
                )
            else:
                self._transition(
                    change_id, ChangeStatus.COMMITTED, "committed", "Kept at this computer. Safe Mode ended and the change stays."
                )
        return self.get(change_id)

    def revert(self, change_id: str, *, reason: str = "Reverted at this computer.") -> Change:
        with self._locks[change_id]:
            held = self._take_held(change_id)
            try:
                held.shell.rollback()
            except Exception as exc:
                log.warning("rollback raised: %r", exc)  # the session is gone either way, and RouterOS reverts when it ends
            self._transition(
                change_id, ChangeStatus.ROLLED_BACK, "rolled_back", f"{reason} RouterOS reverted every command of it."
            )
        return self.get(change_id)

    def close(self) -> None:
        """SageBox is closing: revert what is still held. RouterOS would revert it anyway once the sessions end."""
        for change_id in list(self._held):
            with contextlib.suppress(ChangeError, Exception):
                self.revert(change_id, reason="SageBox closed.")

    # Applying --------------------------------------------------------------------------------------------------------

    def _apply(self, change_id: str) -> None:
        change = self.get(change_id)
        file_name = import_file_name(change_id)
        shell: SafeModeLike | None = None
        api = None
        output = ""
        try:
            self._transition(
                change_id, ChangeStatus.APPLYING, "applying", f"Uploading {file_name} and importing it in Safe Mode."
            )
            if assess(change.commands).blocked:  # the rules are checked again right before the commands run
                raise ChangeError("refused", "The checks refuse these commands now. Nothing was applied.")
            api = self._connections.get(change.router_id)
            api.upload_file(file_name, change.commands.encode("utf-8"))
            shell = api.open_safe_mode()
            report = shell.import_script(file_name)
            output = self._redactor.text(report.raw)[:_OUTPUT_CHARS]
            if not report.ok:
                shell.rollback()
                shell = None
                self._finish(
                    change_id,
                    ChangeStatus.FAILED,
                    f"A command was refused: {report.summary()}. Safe Mode reverted the earlier ones.",
                    output,
                )
                return
            seconds = self._settings.get().safe_mode_seconds
            with self._locks[change_id]:
                timer = threading.Timer(seconds, self._expire, args=(change_id,))
                timer.daemon = True
                self._held[change_id] = _Held(shell, time.monotonic() + seconds, timer)
                shell = None  # held now; keep or revert closes it
                self._transition(
                    change_id,
                    ChangeStatus.APPLIED,
                    "applied",
                    f"All commands ran. Safe Mode holds them for {seconds} seconds; keep them or they are reverted.",
                    output=output,
                )
                timer.start()
        except Exception as exc:
            log.warning("apply of %s failed: %r", change_id, exc)
            if shell is not None:
                with contextlib.suppress(Exception):
                    shell.rollback()
            message = exc.message if isinstance(exc, ChangeError) else f"{type(exc).__name__}: {exc}"
            self._finish(change_id, ChangeStatus.FAILED, f"The change was not applied. {message}", output)
        finally:
            if api is not None:
                with contextlib.suppress(Exception):
                    api.remove_file(file_name)
            self._apply_threads.pop(change_id, None)

    def _expire(self, change_id: str) -> None:
        with contextlib.suppress(ChangeError, Exception):
            self.revert(change_id, reason=f"Nobody decided within {self._settings.get().safe_mode_seconds} seconds.")

    def _take_held(self, change_id: str) -> _Held:
        held = self._held.pop(change_id, None)
        if held is None:
            status = self.get(change_id).status.value
            raise ChangeError("not_applied", f"This change is {status}; no Safe Mode session holds it.")
        held.timer.cancel()
        return held

    # Storage ---------------------------------------------------------------------------------------------------------

    def _insert(
        self,
        *,
        router_id: str,
        session_id: str | None,
        title: str,
        summary: str,
        commands: str,
        findings: dict[str, Any],
        source: str,
        status: ChangeStatus,
    ) -> Change:
        change_id = uuid.uuid4().hex[:12]
        now = utcnow_precise()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO change_requests (id, router_id, session_id, title, summary, commands, commands_sha256, findings, source, "
                "status, safe_mode, output, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '', ?, ?)",
                (
                    change_id,
                    router_id,
                    session_id,
                    title,
                    summary,
                    commands,
                    hashlib.sha256(commands.encode("utf-8")).hexdigest(),
                    json.dumps(findings),
                    source,
                    status.value,
                    now,
                    now,
                ),
            )
            detail = "Refused by the checks." if status is ChangeStatus.INVALID else "Checked; waiting for a decision."
            conn.execute(
                "INSERT INTO change_events (change_id, at, kind, detail) VALUES (?, ?, ?, ?)",
                (change_id, now, "invalid" if status is ChangeStatus.INVALID else "proposed", detail),
            )
        return self.get(change_id)

    def _transition(self, change_id: str, status: ChangeStatus, kind: str, detail: str, *, output: str | None = None) -> None:
        now = utcnow_precise()
        with self._db.transaction() as conn:
            if output is None:
                conn.execute("UPDATE change_requests SET status = ?, updated_at = ? WHERE id = ?", (status.value, now, change_id))
            else:
                conn.execute(
                    "UPDATE change_requests SET status = ?, output = ?, updated_at = ? WHERE id = ?",
                    (status.value, output, now, change_id),
                )
            conn.execute(
                "INSERT INTO change_events (change_id, at, kind, detail) VALUES (?, ?, ?, ?)", (change_id, now, kind, detail)
            )

    def _finish(self, change_id: str, status: ChangeStatus, detail: str, output: str) -> None:
        with self._locks[change_id]:
            self._transition(change_id, status, status.value, detail, output=output)

    def _change(self, row: Any) -> Change:
        held = self._held.get(row["id"])
        return Change(
            id=row["id"],
            router_id=row["router_id"],
            router_title=row["router_title"],
            session_id=row["session_id"],
            title=row["title"],
            summary=row["summary"],
            commands=row["commands"],
            commands_sha256=row["commands_sha256"],
            findings=json.loads(row["findings"]) if row["findings"] else {},
            source=row["source"],
            status=ChangeStatus(row["status"]),
            safe_mode=bool(row["safe_mode"]),
            output=row["output"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            seconds_left=max(0, int(held.deadline - time.monotonic())) if held else None,
        )

    def _recover(self) -> None:
        """A change left ``approved``, ``applying`` or ``applied`` by a crash was reverted by RouterOS when the session ended."""
        placeholders = ",".join("?" for _ in LIVE)
        now = utcnow_precise()
        with self._db.transaction() as conn:
            stale = conn.execute(
                f"SELECT id FROM change_requests WHERE status IN ({placeholders})", [s.value for s in LIVE]
            ).fetchall()
            for row in stale:
                conn.execute("UPDATE change_requests SET status = 'rolled_back', updated_at = ? WHERE id = ?", (now, row["id"]))
                conn.execute(
                    "INSERT INTO change_events (change_id, at, kind, detail) VALUES (?, ?, 'rolled_back', ?)",
                    (
                        row["id"],
                        now,
                        "SageBox was not running. RouterOS reverts a change held by Safe Mode when the session ends.",
                    ),
                )


_SELECT = "SELECT c.*, r.title AS router_title FROM change_requests c JOIN routers r ON r.id = c.router_id"
