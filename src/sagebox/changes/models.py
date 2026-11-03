"""A change to a router, and the states it passes through.

``invalid`` and ``pending`` are where a proposal starts: the first when a check refused it (the agent gets the reasons and can
try again), the second when it waits for a person. Only a person's approval moves it on, through ``approved``, ``applying`` and
``applied`` (held by Safe Mode) to ``committed`` (kept) or ``rolled_back`` (reverted by the person, by the timer or because
SageBox stopped). ``failed`` means a command was refused during the apply; Safe Mode then reverted what had run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ChangeStatus(StrEnum):
    INVALID = "invalid"
    PENDING = "pending"
    REJECTED = "rejected"
    APPROVED = "approved"
    APPLYING = "applying"
    APPLIED = "applied"
    COMMITTED = "committed"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


#: States in which RouterOS may still hold uncommitted changes, or SageBox is working on the router.
LIVE = frozenset({ChangeStatus.APPROVED, ChangeStatus.APPLYING, ChangeStatus.APPLIED})


@dataclass
class Change:
    id: str
    router_id: str
    router_title: str
    session_id: str | None
    title: str
    summary: str
    commands: str
    commands_sha256: str
    #: ``{"script": [...], "router": {...} | None, "refused": [...], "unresolved": [...]}`` as recorded when it was proposed.
    findings: dict[str, Any]
    source: str
    status: ChangeStatus
    safe_mode: bool
    output: str
    created_at: str
    updated_at: str
    events: list[dict[str, Any]] = field(default_factory=list)
    #: Seconds left until Safe Mode reverts an applied change nobody has decided on. ``None`` unless it is applied.
    seconds_left: int | None = None

    @property
    def needs_confirmation(self) -> bool:
        """Commands the script check could not place: the person types a phrase before approving."""
        return bool(self.findings.get("unresolved"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "router_id": self.router_id,
            "router_title": self.router_title,
            "session_id": self.session_id,
            "title": self.title,
            "summary": self.summary,
            "commands": self.commands,
            "commands_sha256": self.commands_sha256,
            "findings": self.findings,
            "needs_confirmation": self.needs_confirmation,
            "source": self.source,
            "status": self.status.value,
            "safe_mode": self.safe_mode,
            "output": self.output,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "events": self.events,
            "seconds_left": self.seconds_left,
        }
