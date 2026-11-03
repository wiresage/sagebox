"""The demo assistant drives the real tools: a request for a VLAN ends in a pending change, never in an applied one."""

from __future__ import annotations

import json
import time
from typing import Any

from sagebox.agent.demo import router_in_view
from sagebox.agent.events import dump
from sagebox.changes import ChangeStatus
from sagebox.state import AppState, build_state


async def ask(state: AppState, text: str, router_id: str | None = None) -> list[dict[str, Any]]:
    assert state.agent is not None
    chat = state.agent.chats.create()
    return [json.loads(dump(e)) async for e in state.agent.chats.run(chat["id"], text, router_id)]


async def test_a_vlan_request_ends_in_a_pending_change_on_the_router_in_view() -> None:
    state = build_state(demo=True)
    router = state.inventory.find("demo-branch")
    frames = await ask(state, "Please add a VLAN for the guests", router.id)
    tools = [f["toolCallName"] for f in frames if f["type"] == "TOOL_CALL_START"]
    assert tools == ["read_menu", "validate_routeros", "propose_change"]
    card = next(f for f in frames if f["type"] == "CUSTOM")
    assert state.changes is not None
    change = state.changes.get(card["value"]["change_id"])
    assert change.status is ChangeStatus.PENDING and change.router_title == "demo-branch"
    api = state.connections.get(router.id)
    assert "vlan30" not in [r["name"] for r in api.read_rows("/interface").rows]  # nothing was applied


async def test_approving_the_proposed_change_adds_the_vlan() -> None:
    state = build_state(demo=True)
    frames = await ask(state, "add vlan 30")
    change_id = next(f for f in frames if f["type"] == "CUSTOM")["value"]["change_id"]
    assert state.changes is not None
    change = state.changes.get(change_id)
    nonce = state.changes.issue_nonce(change_id)
    state.changes.approve(change_id, nonce=nonce, sha256=change.commands_sha256)
    deadline = time.monotonic() + 5
    while state.changes.get(change_id).status is not ChangeStatus.APPLIED and time.monotonic() < deadline:
        time.sleep(0.02)
    api = state.connections.get(change.router_id)
    assert "vlan30" in [r["name"] for r in api.read_rows("/interface").rows]
    state.changes.revert(change_id)


async def test_a_status_request_reads_the_router_and_anything_else_gets_the_introduction() -> None:
    state = build_state(demo=True)
    status = await ask(state, "What is the status of this router?")
    assert [f["toolCallName"] for f in status if f["type"] == "TOOL_CALL_START"] == ["get_router_info"]
    other = await ask(state, "hello")
    said = "".join(str(f["delta"]) for f in other if f["type"] == "TEXT_MESSAGE_CONTENT")
    assert "demo assistant" in said


def test_the_router_in_view_comes_from_the_context_line() -> None:
    assert router_in_view('[SageBox context: the person has the router "lab-1" open.]\n\nhi') == "lab-1"
    assert router_in_view("no context") == "demo-edge"


async def test_a_traffic_request_shows_a_chart_and_a_form_request_shows_a_form() -> None:
    state = build_state(demo=True)
    chart = await ask(state, "Show me a chart of the traffic")
    view = next(f for f in chart if f["type"] == "CUSTOM")
    assert view["name"] == "sagebox.ui"
    components = view["value"]["messages"][1]["updateComponents"]["components"]
    assert [c["component"] for c in components].count("LineChart") == 2

    form = await ask(state, "I want a form to add a VLAN")
    surface = next(f for f in form if f["type"] == "CUSTOM")["value"]
    kinds = [c["component"] for c in surface["messages"][1]["updateComponents"]["components"]]
    assert {"TextField", "SelectField", "Button"} <= set(kinds)
    assert surface["messages"][2]["updateDataModel"]["value"]["form"]["vid"] == "30"
