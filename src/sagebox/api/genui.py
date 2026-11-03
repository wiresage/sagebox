"""What a view's buttons call: a typed action becomes a change request that still waits for approval."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from sagebox.api.deps import State, problem
from sagebox.changes import InvalidProposal
from sagebox.genui import ActionNotFound, InvalidInputs, render_action

router = APIRouter()


class ActionRequest(BaseModel):
    name: str = Field(max_length=60)
    context: dict[str, Any] = Field(default_factory=dict, max_length=20)
    #: The chat the view is in, to link the change to it. Unknown ids are ignored.
    chat_id: str | None = Field(default=None, max_length=40)


@router.post("/api/genui/actions", response_model=None)
async def run_action(body: ActionRequest, state: State) -> Any:
    if state.changes is None:
        raise RuntimeError("The change engine is not set up in this app state.")
    try:
        inputs, rendered = render_action(body.name, body.context)
    except ActionNotFound as exc:
        return problem(404, "action_not_found", str(exc))
    except InvalidInputs as exc:
        return JSONResponse(
            {
                "code": "invalid_action_inputs",
                "message": str(exc),
                "problems": [{"field": f, "message": m} for f, m in exc.problems],
            },
            status_code=422,
        )
    changes = state.changes
    try:
        change = await asyncio.to_thread(
            lambda: changes.propose(
                router_ref=inputs.router,
                title=rendered.title,
                summary=rendered.summary,
                commands=rendered.script,
                source="form",
                session_id=body.chat_id,
            )
        )
    except InvalidProposal as exc:
        reasons = [r["reason"] for r in exc.change.findings.get("refused", [])] or ["The checks refused the change."]
        return JSONResponse({"code": "change_refused", "message": " ".join(reasons), "change_id": exc.change.id}, status_code=422)
    return {"change_id": change.id}
