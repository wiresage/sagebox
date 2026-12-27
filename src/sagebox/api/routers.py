"""Saved routers, connecting, trusting a host key, the dashboard and the table views."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from sagebox.api.deps import State
from sagebox.inventory import Router, RouterCreate, RouterUpdate
from sagebox.routeros.errors import RouterOSError
from sagebox.routeros.metrics import read_metrics
from sagebox.routeros.transport import note
from sagebox.routeros.views import TABLES, menu_for_browser, table
from sagebox.secrets.redaction import redact_data

router = APIRouter(prefix="/api")


class TrustRequest(BaseModel):
    fingerprint: str


def _columns_of(rows: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, None] = {}
    for row in rows:
        for key in row:
            seen.setdefault(key, None)
    keys = list(seen)
    return ([".id"] if ".id" in seen else []) + [k for k in keys if k != ".id"]


@router.get("/routers")
def list_routers(state: State) -> list[dict[str, Any]]:
    return [{**r.model_dump(), "connected": state.connections.is_connected(r.id)} for r in state.inventory.list()]


@router.post("/routers", status_code=201)
def create_router(data: RouterCreate, state: State) -> Router:
    state.redactor.add(data.password)
    return state.inventory.create(data)


@router.get("/routers/{router_id}")
def get_router(router_id: str, state: State) -> Router:
    return state.inventory.get(router_id)


@router.patch("/routers/{router_id}")
def update_router(router_id: str, data: RouterUpdate, state: State) -> Router:
    state.redactor.add(data.password or "")
    updated = state.inventory.update(router_id, data)
    state.connections.close(router_id)  # new address or credentials: connect afresh next time
    return updated


@router.delete("/routers/{router_id}", status_code=204)
def delete_router(router_id: str, state: State) -> None:
    state.connections.close(router_id)
    state.live.forget(router_id)
    state.inventory.delete(router_id)


@router.post("/routers/{router_id}/connect")
def connect(router_id: str, state: State) -> dict[str, Any]:
    """Open the session. Answers 409 with the fingerprint while the host key is not trusted yet."""
    api = state.connections.get(router_id)
    try:
        info = api.info()
    except RouterOSError as exc:  # logged in, but the router would not give its version: say so in the log the person sees
        step: list[str] = list(getattr(api, "log", []))
        note(step, f"Logged in, but reading the version and identity failed: {exc}")
        exc.log = tuple(step)
        state.connections.close(router_id)
        raise
    return {"connected": True, "info": info.to_dict()}


@router.post("/routers/{router_id}/trust")
def trust(router_id: str, body: TrustRequest, state: State) -> Router:
    """Pin the host key the user confirmed. Fails when the router no longer presents that exact key."""
    return state.connections.trust(router_id, body.fingerprint)


@router.post("/routers/{router_id}/disconnect", status_code=204)
def disconnect(router_id: str, state: State) -> None:
    state.inventory.get(router_id)
    state.connections.close(router_id)


@router.get("/routers/{router_id}/dashboard")
def dashboard(router_id: str, state: State) -> dict[str, Any]:
    api = state.connections.get(router_id)
    return {"info": api.info().to_dict(), "fetched_at": time.time()}


@router.get("/routers/{router_id}/metrics")
def metrics(router_id: str, state: State) -> dict[str, Any]:
    return {"metrics": read_metrics(state.connections.get(router_id)), "fetched_at": time.time()}


@router.get("/tables")
def table_specs() -> list[dict[str, Any]]:
    return [spec.to_dict() for spec in TABLES.values()]


@router.get("/routers/{router_id}/tables/{name}")
def read_table(router_id: str, name: str, state: State) -> dict[str, Any]:
    spec = table(name)
    api = state.connections.get(router_id)
    result = api.read_rows(spec.menu, limit=spec.limit, tail=spec.tail)
    rows = redact_data(result.rows, state.redactor.secrets)
    state.live.update(router_id, name, rows)
    return {
        "spec": spec.to_dict(),
        "total": result.total,
        "truncated": result.truncated,
        "rows": rows,
        "fetched_at": time.time(),
    }


@router.get("/routers/{router_id}/menu")
def browse_menu(
    router_id: str, state: State, path: str = Query(..., max_length=200), limit: int = Query(500, ge=1, le=2000)
) -> dict[str, Any]:
    """Any menu, read only. Values under sensitive keys are masked."""
    menu = menu_for_browser(path)
    api = state.connections.get(router_id)
    result = api.read_rows(menu, limit=limit)
    rows = redact_data(result.rows, state.redactor.secrets)
    return {"path": menu, "total": result.total, "truncated": result.truncated, "columns": _columns_of(rows), "rows": rows}


@router.get("/routers/{router_id}/traffic")
def traffic(router_id: str, state: State, interfaces: str = Query(..., max_length=400)) -> dict[str, Any]:
    names = [n.strip() for n in interfaces.split(",") if n.strip()][:8]
    api = state.connections.get(router_id)
    samples = {name: api.monitor_traffic(name) for name in names}
    return {"samples": samples, "at": time.time()}
