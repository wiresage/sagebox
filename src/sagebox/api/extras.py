"""Settings, neighbor discovery, search and the terminal WebSocket."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from sagebox.api.deps import State, problem
from sagebox.components import components
from sagebox.routeros.errors import RouterOSError
from sagebox.routeros.views import TABLES
from sagebox.search import search_views
from sagebox.secrets.redaction import redact_data
from sagebox.settings import Settings
from sagebox.state import AppState

router = APIRouter()


# settings ---------------------------------------------------------------------------------------------------------------


class SettingsPatch(BaseModel):
    theme: str | None = None
    safe_mode_seconds: int | None = None
    strict_script_check: bool | None = None


@router.get("/api/settings")
def get_settings(state: State) -> Settings:
    return state.settings.get()


@router.put("/api/settings", response_model=None)
def put_settings(patch: SettingsPatch, state: State) -> Any:
    try:
        return state.settings.update(patch.model_dump(exclude_none=True))
    except ValidationError as exc:
        first = exc.errors()[0]
        return problem(422, "invalid_setting", f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}")


@router.get("/api/components")
def bundled_components() -> list[dict[str, str | None]]:
    return components()


# discovery --------------------------------------------------------------------------------------------------------------


@router.get("/api/neighbors")
def neighbors(state: State) -> dict[str, Any]:
    """Routers seen on the local network (MNDP). The listener starts on first use."""
    state.discovery.start()
    return {
        "listening": state.discovery.listening,
        "error": state.discovery.error,
        "neighbors": [n.to_dict() for n in state.discovery.neighbors()],
    }


@router.post("/api/neighbors/refresh")
def refresh_neighbors(state: State) -> dict[str, Any]:
    state.discovery.start()
    state.discovery.refresh()
    return {"listening": state.discovery.listening, "error": state.discovery.error}


# search -----------------------------------------------------------------------------------------------------------------


@router.get("/api/search")
def search(
    state: State, q: str = Query("", max_length=120), router_id: str | None = Query(None, alias="router")
) -> dict[str, Any]:
    """Views, RouterOS menus and parameters, and live rows of the router the user is looking at."""
    query = q.strip()
    if not query:
        return {"results": []}
    known = router_id if router_id and any(r.id == router_id for r in state.inventory.list()) else None
    if known and not state.live.has(known):
        _prime_live_index(state, known)
    results = [h.to_dict() for h in search_views(query, known)]
    if known:
        results += [h.to_dict() for h in state.live.search(known, query)]
    results += [h.to_dict() for h in state.schema_index().search(query)]
    return {"results": results}


def _prime_live_index(state: AppState, router_id: str) -> None:
    """Read every table view once so the first search can find rows. Failures only mean fewer results."""
    try:
        api = state.connections.get(router_id)
    except RouterOSError:
        return
    for name, spec in TABLES.items():
        try:
            rows = api.read_rows(spec.menu, limit=500, tail=spec.tail).rows
        except RouterOSError:
            continue
        state.live.update(router_id, name, redact_data(rows, state.redactor.secrets))


# terminal ---------------------------------------------------------------------------------------------------------------


@router.websocket("/ws/terminal/{router_id}")
async def terminal(websocket: WebSocket, router_id: str, cols: int = 120, rows: int = 32) -> None:
    """A console on the router. Binary frames carry the terminal bytes both ways; a text frame ``{"type": "resize"}`` resizes."""
    state = websocket.app.state.sagebox
    await websocket.accept()
    try:
        api = await asyncio.to_thread(state.connections.get, router_id)
        term = await asyncio.to_thread(api.open_terminal, max(cols, 20), max(rows, 5))
    except Exception as exc:  # report any failure to the page, then close
        await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
        await websocket.close()
        return

    async def pump_output() -> None:
        while True:
            chunk = await asyncio.to_thread(term.read)
            if chunk is None:
                break
            if chunk:
                await websocket.send_bytes(chunk)
        await websocket.send_text(json.dumps({"type": "closed"}))
        with contextlib.suppress(RuntimeError):
            await websocket.close()

    reader = asyncio.create_task(pump_output())
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                await asyncio.to_thread(term.write, message["bytes"])
            elif message.get("text"):
                try:
                    control = json.loads(message["text"])
                except json.JSONDecodeError:
                    continue
                if control.get("type") == "resize":
                    await asyncio.to_thread(term.resize, int(control.get("cols", 120)), int(control.get("rows", 32)))
    except WebSocketDisconnect:
        pass
    finally:
        reader.cancel()
        await asyncio.to_thread(term.close)
