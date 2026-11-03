"""The change engine from the outside: the HTTP routes, the propose_change tool and its card in the chat, and the rule that no
agent code can approve."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sagebox.agent.chat import ChatService
from sagebox.agent.events import dump
from sagebox.agent.runtime import Call, Say, ScriptedRuntime
from sagebox.agent.service import build_agent_service
from sagebox.agent.tools.base import ToolOutput
from sagebox.agent.tools.changes import change_tools
from sagebox.app import create_app
from sagebox.changes.policy import assess
from sagebox.routeros.fake import FakeRouter
from sagebox.security import TOKEN_HEADER
from sagebox.state import AppState, build_state

TOKEN = "t0ken-for-tests"
PORT = 8765
VLAN = "/interface vlan add name=vlan30 vlan-id=30 interface=ether1"


@pytest.fixture
def state() -> AppState:
    return build_state(demo=True)


@pytest.fixture
def client(state: AppState) -> TestClient:
    return TestClient(
        create_app(state, token=TOKEN, port=PORT), base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN}
    )


def propose(state: AppState, script: str = VLAN, router: str = "demo-edge") -> str:
    assert state.changes is not None
    return state.changes.propose(router_ref=router, title="Add VLAN 30", commands=script).id


def wait_for(client: TestClient, change_id: str, status: str) -> dict[str, Any]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        change = client.get(f"/api/changes/{change_id}").json()
        if change["status"] == status:
            return dict(change)
        time.sleep(0.02)
    raise AssertionError(f"{change_id} never became {status}")


# routes -----------------------------------------------------------------------------------------------------------------


def test_the_full_cycle_through_the_routes(client: TestClient, state: AppState) -> None:
    change_id = propose(state)
    listed = client.get("/api/changes").json()
    assert [c["id"] for c in listed] == [change_id] and listed[0]["events"] == []

    card = client.post(f"/api/changes/{change_id}/card").json()
    assert card["status"] == "pending" and card["nonce"] and card["commands"] == VLAN + "\n"
    assert card["findings"]["router"]["ok"] is True

    approved = client.post(f"/api/changes/{change_id}/approve", json={"nonce": card["nonce"], "sha256": card["commands_sha256"]})
    assert approved.status_code == 200
    applied = wait_for(client, change_id, "applied")
    assert applied["seconds_left"] and applied["nonce"] if "nonce" in applied else applied["seconds_left"]

    kept = client.post(f"/api/changes/{change_id}/keep").json()
    assert kept["status"] == "committed"
    api = state.connections.get(state.inventory.find("demo-edge").id)
    assert "vlan30" in [r["name"] for r in api.read_rows("/interface").rows]  # type: ignore[attr-defined]


def test_reverting_and_rejecting_through_the_routes(client: TestClient, state: AppState) -> None:
    first = propose(state)
    card = client.post(f"/api/changes/{first}/card").json()
    client.post(f"/api/changes/{first}/approve", json={"nonce": card["nonce"], "sha256": card["commands_sha256"]})
    wait_for(client, first, "applied")
    assert client.post(f"/api/changes/{first}/revert").json()["status"] == "rolled_back"

    second = propose(state, "/interface vlan add name=vlan31 vlan-id=31 interface=ether1")
    assert client.post(f"/api/changes/{second}/reject").json()["status"] == "rejected"
    assert client.post(f"/api/changes/{second}/card").json()["nonce"] is None  # nothing left to approve


def test_the_routes_refuse_stale_cards_wrong_hashes_and_unknown_changes(client: TestClient, state: AppState) -> None:
    change_id = propose(state)
    card = client.post(f"/api/changes/{change_id}/card").json()
    stale = client.post(f"/api/changes/{change_id}/approve", json={"nonce": "old", "sha256": card["commands_sha256"]})
    assert (stale.status_code, stale.json()["code"]) == (409, "stale_card")
    wrong = client.post(f"/api/changes/{change_id}/approve", json={"nonce": card["nonce"], "sha256": "0" * 64})
    assert (wrong.status_code, wrong.json()["code"]) == (409, "hash_mismatch")
    assert client.post(f"/api/changes/{change_id}/keep").json()["code"] == "not_applied"
    assert client.get("/api/changes/nope").status_code == 404
    assert client.get("/api/changes/nope").json()["code"] == "change_not_found"
    assert client.post("/api/changes/nope/card").status_code == 404


def test_the_list_can_be_filtered_by_router(client: TestClient, state: AppState) -> None:
    propose(state)
    other = state.inventory.find("demo-branch")
    assert client.get(f"/api/changes?router_id={other.id}").json() == []
    assert len(client.get(f"/api/changes?router_id={state.inventory.find('demo-edge').id}").json()) == 1


# the tool ---------------------------------------------------------------------------------------------------------------


async def test_propose_change_returns_text_for_the_model_and_a_card_for_the_person(state: AppState) -> None:
    assert state.changes is not None
    (tool,) = change_tools(state.changes, "chat")
    assert tool.name == "propose_change" and tool.read_only is False
    result = await tool.handler({"router": "demo-edge", "title": "Add VLAN 30", "script": VLAN, "summary": "Guests"})
    assert isinstance(result, ToolOutput)
    body = json.loads(result.text)
    assert body["status"] == "pending" and "Nothing has been applied" in body["message"]
    assert VLAN not in result.text  # the model is not handed its own script back
    assert result.surface == ("sagebox.change", {"change_id": body["change_id"]})
    assert state.changes.get(body["change_id"]).session_id is None  # "chat" is not a stored chat: the link needs a real one


async def test_propose_change_tells_the_model_why_a_proposal_was_refused(state: AppState) -> None:
    assert state.changes is not None
    (tool,) = change_tools(state.changes, "chat")
    reboot = await tool.handler({"router": "demo-edge", "title": "Reboot", "script": "/system reboot"})
    assert isinstance(reboot, str) and reboot.startswith("Error: ") and "reboot" in reboot.lower()
    broken = await tool.handler({"router": "demo-edge", "title": "Broken", "script": ":put (1 +"})
    assert isinstance(broken, str) and "line 1" in broken
    unknown = await tool.handler({"router": "nope", "title": "x", "script": VLAN})
    assert isinstance(unknown, str) and unknown.startswith("Error: ") and "nope" in unknown


def test_the_policy_reads_unplaced_commands_for_risky_words_but_not_quoted_text() -> None:
    assert assess('/nosuchmenu foo comment="reboot later"').refusals == []
    assert assess("/nosuchmenu upgrade now").refusals
    assert assess("/nosuchmenu foo # reboot").refusals == []


# the chat ---------------------------------------------------------------------------------------------------------------


async def test_a_proposal_in_a_chat_puts_a_card_on_screen_and_is_remembered(state: AppState) -> None:
    runtime = ScriptedRuntime(
        lambda _r: [
            Say("I will propose it."),
            Call("propose_change", {"router": "demo-edge", "title": "Add VLAN 30", "script": VLAN, "summary": "Guests"}),
            Say("It waits for your approval."),
        ]
    )
    agent = build_agent_service(state, runtime=runtime)
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chats: ChatService = agent.chats
    chat = chats.create()
    frames = [json.loads(dump(e)) async for e in chats.run(chat["id"], "Add VLAN 30 for guests on ether1")]

    kinds = [f["type"] for f in frames]
    assert kinds.index("TOOL_CALL_RESULT") < kinds.index("CUSTOM")
    card = next(f for f in frames if f["type"] == "CUSTOM")
    assert card["name"] == "sagebox.change"
    change = state.changes.get(card["value"]["change_id"])  # type: ignore[union-attr]
    assert change.status.value == "pending" and change.session_id == chat["id"]
    assert kinds[-1] == "RUN_FINISHED"

    request = runtime.requests[0]
    assert "propose_change" in {t.name for t in request.tools} and "call `propose_change`" in request.system_prompt

    stored = chats.get(chat["id"])["messages"]
    assert [m["role"] for m in stored] == ["user", "assistant", "tool", "sagebox.change", "assistant"]
    assert stored[3]["payload"] == {"change_id": change.id}


async def test_the_surface_event_is_not_part_of_what_the_model_reads(state: AppState) -> None:
    runtime = ScriptedRuntime(lambda _r: [Call("propose_change", {"router": "demo-edge", "title": "t", "script": VLAN})])
    agent = build_agent_service(state, runtime=runtime)
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chat = agent.chats.create()
    frames = [json.loads(dump(e)) async for e in agent.chats.run(chat["id"], "go")]
    result = next(f for f in frames if f["type"] == "TOOL_CALL_RESULT")
    assert "sagebox.change" not in result["content"]


# nothing in the agent can approve ----------------------------------------------------------------------------------------


def test_no_agent_code_calls_the_approval_methods() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "sagebox" / "agent"
    pattern = re.compile(r"\.(approve|reject|keep|revert|issue_nonce|_apply|_held)\b")
    offenders = [
        f"{p.name}:{n}"
        for p in root.rglob("*.py")
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert offenders == []


async def test_the_model_is_given_one_tool_that_can_start_a_change_and_none_that_can_decide(state: AppState) -> None:
    runtime = ScriptedRuntime(lambda _r: [Say("ok")])
    agent = build_agent_service(state, runtime=runtime)
    agent.config.set_secret("openai", "sk-test")
    agent.config.set_active("openai")
    chat = agent.chats.create()
    _ = [e async for e in agent.chats.run(chat["id"], "hi")]
    tools = runtime.requests[0].tools
    assert [t.name for t in tools if not t.read_only] == ["propose_change"]
    assert not [t.name for t in tools if re.search(r"approve|apply|commit|keep|revert|reject", t.name)]
    assert isinstance(state.connections.get(state.inventory.find("demo-edge").id), FakeRouter)
