"""The whole agent stack against a real router: the real Copilot runtime, the real mikrotik-mcp child process with pinned host keys,
SageBox's own SSH tools and the bundled skills. Only the model is a mock, scripted to call the tools.

Needs the lab (it runs once per lab router) and the Copilot runtime (set ``COPILOT_CLI_EXTRACT_DIR`` to keep the download).
Everything here reads.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator

import pytest

from sagebox.agent.events import dump
from sagebox.agent.mcp_bridge import McpBridge
from sagebox.agent.runtime import CopilotRuntime
from sagebox.agent.service import AgentService, build_agent_service
from sagebox.connections import ssh_factory
from sagebox.inventory import RouterCreate
from sagebox.routeros.transport import Endpoint
from sagebox.state import AppState, build_state
from support.mock_llm import MockLLM, Text, ToolCall

pytestmark = pytest.mark.integration


@pytest.fixture
def mock() -> Iterator[MockLLM]:
    with MockLLM([]) as server:
        yield server


@pytest.fixture
async def stack(lab_endpoint_fixture: Endpoint, mock: MockLLM) -> AsyncIterator[tuple[AppState, AgentService]]:
    state = build_state(factory=ssh_factory)
    router = state.inventory.create(
        RouterCreate(
            title="lab",
            host=lab_endpoint_fixture.host,
            port=lab_endpoint_fixture.port,
            username=lab_endpoint_fixture.username,
            password=lab_endpoint_fixture.password,
        )
    )
    state.inventory.set_host_key(router.id, lab_endpoint_fixture.pinned_fingerprint)
    service = build_agent_service(state, runtime=CopilotRuntime(), bridge=McpBridge(state))
    service.config.set_secret("compatible", "mock-key")
    service.config.save("compatible", model="mock-model", base_url=mock.url)
    service.config.set_active("compatible")
    yield state, service
    await service.aclose()
    state.close()


async def ask(service: AgentService, text: str) -> list[dict[str, object]]:
    chat = service.chats.create()
    return [json.loads(dump(e)) async for e in service.chats.run(chat["id"], text)]


def results(frames: list[dict[str, object]]) -> list[str]:
    return [str(f["content"]) for f in frames if f["type"] == "TOOL_CALL_RESULT"]


async def test_the_assistant_reads_a_real_router_through_both_tool_paths(
    stack: tuple[AppState, AgentService], mock: MockLLM, lab_endpoint_fixture: Endpoint
) -> None:
    _state, service = stack
    mock.responses[:] = [
        ToolCall("tool_search_tool", {"query": "system resource uptime"}),
        ToolCall("get_system_resource", {"device": "lab"}),
        ToolCall("read_menu", {"router": "lab", "menu": "/interface", "limit": 3}),
        ToolCall("skill", {"skill": "routeros-fundamentals"}),
        Text("The router is up."),
    ]
    frames = await ask(service, "How is the lab router doing?")
    search, resource, menu, skill = results(frames)[:4]

    assert "get_system_resource" in search  # the router tools are found by search, not offered all at once
    assert "get_system_resource" not in mock.tool_names(0) and "tool_search_tool" in mock.tool_names(0)
    assert "uptime" in resource.lower() or "version" in resource.lower(), (
        resource
    )  # through mikrotik-mcp and its pinned SSH policy
    rows = json.loads(menu)
    assert rows["router"] == "lab" and rows["shown"] >= 1  # through SageBox's own session
    assert "loaded successfully" in skill
    assert frames[-1]["type"] == "RUN_FINISHED"
    assert lab_endpoint_fixture.password not in json.dumps(mock.requests)  # the router password never reached the model


async def test_a_changed_host_key_stops_the_router_tools(stack: tuple[AppState, AgentService], mock: MockLLM) -> None:
    state, service = stack
    router = state.inventory.find("lab")
    state.inventory.set_host_key(router.id, "SHA256:" + "A" * 43)  # a key the router does not present
    mock.responses[:] = [
        ToolCall("tool_search_tool", {"query": "system resource"}),
        ToolCall("get_system_resource", {"device": "lab"}),
        Text("done"),
    ]
    frames = await ask(service, "How is the lab router doing?")
    resource = results(frames)[1]
    assert "uptime" not in resource.lower() and "version" not in resource.lower(), resource
