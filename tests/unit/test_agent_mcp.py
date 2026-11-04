"""The router tools of mikrotik-mcp: what the model may see, which host keys the child accepts, and the real child process."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from typing import Any

import paramiko
import pytest
from mcp import types

from sagebox.agent.mcp_bridge import HELD_BACK, McpBridge, agent_tools, child_command, child_environment, exposed
from sagebox.agent.mcp_child import ENV_PINS, PinnedHostKeys, known_hosts_name
from sagebox.inventory import RouterCreate
from sagebox.routeros.transport import fingerprint
from sagebox.state import AppState, build_state
from support.ssh_server import FakeSSHServer


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("get_system_resource", True),
        ("list_interfaces", True),
        ("search_logs", True),
        ("check_route_path", True),
        ("test_dns_query", True),
        ("clear_logs", False),  # only explains that RouterOS cannot clear its log, and its name promises a change
        ("monitor_logs", False),
        ("scan_wireless_networks", False),
        ("export_section", False),
        ("list_devices", False),
        ("create_filter_rule", False),
        ("remove_ip_address", False),
        ("set_dns_servers", False),
        ("import_configuration", False),
        ("restore_backup", False),
        ("enable_safe_mode", False),
    ],
)
def test_only_tools_that_read_are_exposed(name: str, expected: bool) -> None:
    assert exposed(name) is expected


def test_the_held_back_names_all_look_like_reads_or_are_documented() -> None:
    assert {"clear_logs", "monitor_logs"} <= HELD_BACK


def a_tool(name: str, description: str = "Does a thing.") -> types.Tool:
    return types.Tool(
        name=name, description=description, input_schema={"type": "object", "properties": {"device": {"type": "string"}}}
    )


async def test_wrapped_tools_are_deferred_redacted_and_cut() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    async def call(name: str, arguments: dict[str, Any]) -> str:
        calls.append((name, arguments))
        return "password=hunter2hunter2 " + "x" * 40_000

    tools = agent_tools(
        [a_tool("get_system_resource"), a_tool("clear_logs"), a_tool("create_nat_rule")],
        call,
        lambda text: text.replace("hunter2hunter2", "***"),
    )
    assert [t.name for t in tools] == ["get_system_resource"]
    tool = tools[0]
    assert tool.defer == "auto" and tool.read_only
    assert tool.parameters["properties"] == {"device": {"type": "string"}}
    result = await tool.handler({"device": "lab"})
    assert calls == [("get_system_resource", {"device": "lab"})]
    assert "hunter2hunter2" not in result and "Output cut" in result


def test_only_routers_with_a_pinned_key_reach_the_child() -> None:
    state = build_state(demo=True)
    assert child_environment(state) == {}  # the demo routers have no pinned key
    pinned, unpinned = state.inventory.list()
    state.inventory.set_host_key(pinned.id, "SHA256:abc")
    env = child_environment(state)
    devices = json.loads(env["MIKROTIK_INVENTORY"])
    assert [d["title"] for d in devices] == [pinned.title]
    assert devices[0]["password"] == "demo-password" and devices[0]["allow_ssh_agent"] is False
    assert json.loads(env[ENV_PINS]) == {pinned.host: "SHA256:abc"}
    assert unpinned.title not in env["MIKROTIK_INVENTORY"]


def test_pins_use_the_names_paramiko_asks_with() -> None:
    assert known_hosts_name("10.0.0.1", 22) == "10.0.0.1"
    assert known_hosts_name("10.0.0.1", 2222) == "[10.0.0.1]:2222"


def test_the_pinned_policy_accepts_only_the_pinned_key() -> None:
    key = paramiko.ECDSAKey.generate()
    other = paramiko.ECDSAKey.generate()
    policy = PinnedHostKeys({"router.example": fingerprint(key)})
    client = paramiko.SSHClient()
    policy.missing_host_key(client, "router.example", key)  # no exception
    with pytest.raises(paramiko.SSHException, match="does not match"):
        policy.missing_host_key(client, "router.example", other)
    with pytest.raises(paramiko.SSHException, match="not pinned"):
        policy.missing_host_key(client, "unknown.example", key)


def test_a_source_tree_starts_the_child_as_a_module() -> None:
    assert child_command() == [sys.executable, "-m", "sagebox", "mcp-mikrotik"]


# The real child process ---------------------------------------------------------------------------------------------------


@pytest.fixture
def server() -> Iterator[FakeSSHServer]:
    srv = FakeSSHServer()
    srv.handler = lambda command: "uptime: 1h2m3s\nversion: 7.99\n"
    yield srv
    srv.stop()


def lab_state(server: FakeSSHServer, *, pin: str | None) -> AppState:
    state = build_state(demo=True)
    router = state.inventory.create(
        RouterCreate(title="lab", host=server.host, port=server.port, username=server.username, password=server.password)
    )
    if pin:
        state.inventory.set_host_key(router.id, pin)
    return state


@pytest.mark.slow
async def test_the_child_serves_read_tools_and_checks_the_host_key(server: FakeSSHServer) -> None:
    state = lab_state(server, pin=server.fingerprint)
    bridge = McpBridge(state)
    try:
        tools = {t.name: t for t in await bridge.tools()}
        assert "get_system_resource" in tools and "list_interfaces" in tools
        assert not [n for n in tools if n.startswith(("create_", "remove_", "set_", "update_", "enable_", "disable_"))]
        assert "clear_logs" not in tools and "monitor_logs" not in tools

        reply = await tools["get_system_resource"].handler({"device": "lab"})
        assert server.commands, reply  # the command reached the router through the pinned connection
        assert "7.99" in reply

        server.commands.clear()
        server.rotate_host_key()  # the router now shows another key than the one SageBox pinned
        refused = await tools["get_system_resource"].handler({"device": "lab"})
        assert server.commands == []  # refused before any credential was sent
        assert "7.99" not in refused
    finally:
        await bridge.close()


@pytest.mark.slow
async def test_a_router_without_a_pinned_key_is_not_given_to_the_child(server: FakeSSHServer) -> None:
    bridge = McpBridge(lab_state(server, pin=None))
    try:
        assert await bridge.tools() == []
    finally:
        await bridge.close()
