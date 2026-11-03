"""Changes: list, show, approve, reject, keep and revert. The approval routes are for the UI; no agent tool calls them."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from sagebox.api.deps import State
from sagebox.changes import ChangeService
from sagebox.state import AppState

router = APIRouter()


class Approval(BaseModel):
    nonce: str = Field(max_length=200)
    sha256: str = Field(max_length=100)
    confirmation: str | None = Field(default=None, max_length=100)


def service_of(state: AppState) -> ChangeService:
    if state.changes is None:
        raise RuntimeError("The change engine is not set up in this app state.")
    return state.changes


@router.get("/api/changes")
def list_changes(state: State, router_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    changes = service_of(state).summaries(router_id, limit=max(1, min(limit, 500)))
    return [{**c.to_dict(), "events": []} for c in changes]


@router.get("/api/changes/{change_id}")
def get_change(change_id: str, state: State) -> dict[str, Any]:
    return service_of(state).get(change_id).to_dict()


@router.post("/api/changes/{change_id}/card")
def card(change_id: str, state: State) -> dict[str, Any]:
    """The change and, while it waits for a decision, the one-time nonce that goes with the approval."""
    service = service_of(state)
    change = service.get(change_id)
    nonce = service.issue_nonce(change_id) if change.status.value == "pending" else None
    return {**change.to_dict(), "nonce": nonce}


@router.post("/api/changes/{change_id}/approve")
async def approve(change_id: str, body: Approval, state: State) -> dict[str, Any]:
    service = service_of(state)
    change = await asyncio.to_thread(
        lambda: service.approve(change_id, nonce=body.nonce, sha256=body.sha256, confirmation=body.confirmation)
    )
    return change.to_dict()


@router.post("/api/changes/{change_id}/reject")
def reject(change_id: str, state: State) -> dict[str, Any]:
    return service_of(state).reject(change_id).to_dict()


@router.post("/api/changes/{change_id}/keep")
async def keep(change_id: str, state: State) -> dict[str, Any]:
    return (await asyncio.to_thread(service_of(state).keep, change_id)).to_dict()


@router.post("/api/changes/{change_id}/revert")
async def revert(change_id: str, state: State) -> dict[str, Any]:
    return (await asyncio.to_thread(service_of(state).revert, change_id)).to_dict()
