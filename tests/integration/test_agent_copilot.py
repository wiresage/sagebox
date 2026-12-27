"""The real Copilot SDK runtime, with a mock OpenAI server standing in for the model service.

It proves the parts no unit test can: that the runtime process starts, that only SageBox's tools and the skill reader reach the
model, that the system prompt carries SageBox's identity and not Copilot's, that a tool call round-trips through our handler with
masked secrets, and that a chat survives a new runtime. No key, no network beyond loopback.

The first start downloads the runtime (about 150 MB). Point ``COPILOT_CLI_EXTRACT_DIR`` at a folder to keep it between runs.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from sagebox import paths
from sagebox.agent.chat import ChatService
from sagebox.agent.events import dump
from sagebox.agent.runtime import CopilotRuntime
from sagebox.agent.service import build_agent_service
from sagebox.state import AppState, build_state
from support.mock_llm import MockLLM, Text, ToolCall

pytestmark = pytest.mark.integration


@pytest.fixture
def mock() -> Iterator[MockLLM]:
    with MockLLM([ToolCall("list_routers"), Text("You have demo-edge and demo-branch.")]) as server:
        yield server


@pytest.fixture
async def agent(mock: MockLLM) -> AsyncIterator[tuple[AppState, ChatService, CopilotRuntime]]:
    state = build_state(demo=True)
    runtime = CopilotRuntime()
    service = build_agent_service(state, runtime=runtime)
    service.config.set_secret("compatible", "mock-key")
    service.config.save("compatible", model="mock-model", base_url=mock.url)
    service.config.set_active("compatible")
    yield state, service.chats, runtime
    await runtime.close()


async def ask(chats: ChatService, chat_id: str, text: str) -> list[dict[str, object]]:
    return [json.loads(dump(e)) async for e in chats.run(chat_id, text)]


async def test_a_chat_turn_runs_through_the_copilot_runtime(
    agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM
) -> None:
    _state, chats, _runtime = agent
    chat = chats.create()
    frames = await ask(chats, chat["id"], "Which routers do I have?")
    kinds = [f["type"] for f in frames]
    assert kinds[0] == "RUN_STARTED" and kinds[-1] == "RUN_FINISHED", frames
    call = next(f for f in frames if f["type"] == "TOOL_CALL_START")
    assert call["toolCallName"] == "list_routers"
    result = next(f for f in frames if f["type"] == "TOOL_CALL_RESULT")
    assert "demo-edge" in str(result["content"])
    assert (
        "".join(str(f["delta"]) for f in frames if f["type"] == "TEXT_MESSAGE_CONTENT").strip()
        == "You have demo-edge and demo-branch."
    )

    exposed = set(mock.tool_names(0))
    assert {"list_routers", "get_router_info", "read_menu", "validate_routeros"} <= exposed
    assert "skill" in exposed or not (Path(__file__).parents[2] / "src/sagebox/knowledge/skills").is_dir()
    assert not {
        n for n in exposed if n in {"bash", "powershell", "shell", "view", "edit", "create", "write", "grep", "glob", "web_fetch"}
    }
    system = mock.system_text(0)
    assert "SageBox assistant" in system and "GitHub Copilot" not in system and "Untrusted text" in system
    assert mock.requests[0]["model"] == "mock-model" and mock.requests[0]["stream"] is True

    stored = chats.get(chat["id"])
    assert [m["role"] for m in stored["messages"]] == ["user", "tool", "assistant"]


async def test_a_second_turn_keeps_the_session_and_a_new_runtime_resumes_it(
    agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM
) -> None:
    state, chats, runtime = agent
    mock.responses.extend([Text("First answer."), Text("Second answer."), Text("Third answer.")])
    chat = chats.create()
    await ask(chats, chat["id"], "Which routers do I have?")  # consumes the two scripted responses above
    await ask(chats, chat["id"], "Say something else")
    live_requests = len(mock.requests)
    joined = json.dumps(mock.requests[-1]["messages"])
    assert "Which routers do I have?" in joined  # the live session remembers

    await runtime.close()  # an app restart: the runtime process is gone, what it saved on disk and the stored chat are not
    again = CopilotRuntime()
    service = build_agent_service(state, runtime=again)
    try:
        await ask(service.chats, chat["id"], "And one more thing")
        resumed = json.dumps(mock.requests[live_requests]["messages"])
        assert "Which routers do I have?" in resumed and "Say something else" in resumed  # the earlier turns as they were
        assert any(m.get("role") == "tool" for m in mock.requests[live_requests]["messages"])  # a text summary would drop this
        assert "continues an earlier conversation" not in resumed
    finally:
        await again.close()


async def test_the_history_is_replayed_as_text_when_the_saved_session_is_gone(
    agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM
) -> None:
    state, chats, runtime = agent
    mock.responses.extend([Text("First answer."), Text("Second answer.")])
    chat = chats.create()
    await ask(chats, chat["id"], "Which routers do I have?")
    await runtime.close()
    shutil.rmtree(paths.copilot_home() / "session-state")  # what the runtime saved is lost, the stored chat is not
    again = CopilotRuntime()
    service = build_agent_service(state, runtime=again)
    try:
        await ask(service.chats, chat["id"], "And one more thing")
        replay = json.dumps(mock.requests[-1]["messages"])
        assert "continues an earlier conversation" in replay and "Which routers do I have?" in replay
    finally:
        await again.close()


def saved_copies(marker: str) -> list[str]:
    """The files under the runtime's home that contain the text."""
    home = paths.copilot_home()
    found: list[str] = []
    for path in home.rglob("*"):
        try:
            if path.is_file() and marker.encode() in path.read_bytes():
                found.append(str(path.relative_to(home)))
        except OSError:
            pass  # a lock file of the running runtime
    return found


@pytest.mark.parametrize("restart", [False, True], ids=["runtime running", "after a restart"])
async def test_deleting_a_chat_removes_the_runtimes_saved_copy_of_it(
    agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM, restart: bool
) -> None:
    state, chats, runtime = agent
    marker = "ZEBRA-MARKER-4711"
    mock.responses[:] = [Text("Noted.")]
    chat = chats.create()
    await ask(chats, chat["id"], f"Remember {marker}")
    assert saved_copies(marker)  # the runtime keeps the conversation on disk, so that it can be resumed
    assert "mock-key" not in "".join(p.read_text(errors="ignore") for p in paths.copilot_home().rglob("*.jsonl"))

    other = runtime
    if restart:
        await runtime.close()
        other = CopilotRuntime()
        chats = build_agent_service(state, runtime=other).chats  # no runtime process yet: deleting must start one to clean up
    try:
        chats.delete(chat["id"])
        await chats.forget(chat["id"])
        assert saved_copies(marker) == []
    finally:
        if restart:
            await other.close()


async def test_a_secret_in_a_tool_result_never_reaches_the_model(
    agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM
) -> None:
    state, chats, _runtime = agent
    secret = "hunter2hunter2"
    state.redactor.add(secret)
    router = state.inventory.find("demo-edge")
    state.connections.get(router.id).tables["/interface"][0]["comment"] = f"key {secret}"  # type: ignore[attr-defined]
    mock.responses[:] = [ToolCall("read_menu", {"router": "demo-edge", "menu": "/interface", "limit": 1}), Text("Done.")]
    chat = chats.create()
    await ask(chats, chat["id"], "Show me the interfaces")
    assert secret not in json.dumps(mock.requests)
    assert "demo-edge" in json.dumps(mock.requests[1]["messages"])  # the rows themselves did arrive


async def test_models_come_from_the_model_service(agent: tuple[AppState, ChatService, CopilotRuntime], mock: MockLLM) -> None:
    state, _chats, _runtime = agent
    from fastapi.testclient import TestClient

    from sagebox.app import create_app
    from sagebox.security import TOKEN_HEADER

    client = TestClient(create_app(state, token="t", port=8765), base_url="http://127.0.0.1:8765", headers={TOKEN_HEADER: "t"})
    state.demo = False  # the model list is not faked outside demo mode
    body = client.get("/api/providers/compatible/models").json()
    assert body == {"models": ["mock-model"], "live": True, "message": None, "details": None}
    assert client.post("/api/providers/compatible/test").json()["ok"] is True
    assert any(p.startswith("GET") and p.endswith("/models") for p in mock.paths)
