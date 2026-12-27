"""Arguments of the router read tools are plain text before mikrotik-mcp sees them."""

from __future__ import annotations

import pytest

from sagebox.agent.mcp_bridge import McpBridge, plain


@pytest.mark.parametrize(
    "value", ["ether1", "*1A", "192.168.88.0/24", "AA:BB:CC:DD:EE:FF", "system,info", "guest wifi", ["ether1"], 5, None]
)
def test_ordinary_arguments_pass(value: object) -> None:
    assert plain(value)


@pytest.mark.parametrize("value", ['a"b', "a;b", "[a]", "$a", "a=b", "a\nb", "a\rb", "a{b}", "a\\b", ["ok", "a;b"], {"k": "[a]"}])
def test_router_syntax_is_refused(value: object) -> None:
    assert not plain(value)


async def test_a_refused_call_never_reaches_the_child() -> None:
    bridge = McpBridge(None)  # type: ignore[arg-type]  # refused before the state or the child is touched
    answer = await bridge._call("get_user", {"device": "A", "name": "a;b"})
    assert "plain text only" in answer
