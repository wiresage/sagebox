"""The Claude plan runtime, without the real CLI: a stand-in program plays its stream-json."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from sagebox.agent import claude_code
from sagebox.agent.events import RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted
from sagebox.agent.mcp_http import ToolServer
from sagebox.agent.providers import ProviderNotReady, ProviderSettings, get_provider
from sagebox.agent.tools.base import AgentTool, schema


def _tool() -> AgentTool:
    async def handler(arguments: dict[str, Any]) -> str:
        return f"hello {arguments.get('name', '')}"

    return AgentTool("greet", "Says hello.", schema({"name": {"type": "string"}}), handler)


def test_the_tool_server_wants_its_token_and_runs_tools() -> None:
    async def main() -> None:
        async with ToolServer([_tool()], "secret-token") as server, httpx.AsyncClient() as client:
            call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "greet", "arguments": {"name": "a"}}}
            assert (await client.post(server.url, json=call)).status_code == 401
            headers = server.client_config()["mcpServers"]["sagebox"]["headers"]
            assert (await client.get(server.url, headers=headers)).status_code == 405
            answer = (await client.post(server.url, json=call, headers=headers)).json()
            assert answer["result"] == {"content": [{"type": "text", "text": "hello a"}], "isError": False}
            note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            assert (await client.post(server.url, json=note, headers=headers)).status_code == 202
            listed = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
            assert (await client.post(server.url, json=listed, headers=headers)).json()["result"]["tools"][0]["name"] == "greet"

    asyncio.run(main())


def test_stream_json_becomes_agent_events() -> None:
    translator = claude_code.Translator()
    lines: list[dict[str, Any]] = [
        {"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}},
        {
            "type": "stream_event",
            "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hi"}},
        },
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "Hi"}]}},
        {
            "type": "assistant",
            "message": {"id": "m1", "content": [{"type": "tool_use", "id": "t1", "name": "mcp__sagebox__greet", "input": {}}]},
        },
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"text": "hello"}]}]}},
        {"type": "result", "subtype": "success", "is_error": False},
    ]
    events = [event for line in lines for event in translator.feed(line)]
    assert events == [
        TextDelta("m1-0", "Hi"),
        TextDone("m1-0", "Hi"),
        ToolStarted("t1", "greet", {}),
        ToolFinished("t1", "greet", True, "hello"),
    ]
    assert translator.finished


def test_a_signed_out_cli_is_an_authorization_failure() -> None:
    line = {"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in. Please run /login"}
    [event] = claude_code.Translator().feed(line)
    assert isinstance(event, RunFailed) and event.code == "authorization"


def test_the_command_gives_the_model_only_sageboxs_tools() -> None:
    arguments = claude_code.command("claude", system_prompt="p", mcp_config=Path("c.json"), model="sonnet", effort="low")
    assert arguments[arguments.index("--tools") + 1] == "ToolSearch"
    assert arguments[arguments.index("--setting-sources") + 1] == ""
    assert "--strict-mcp-config" in arguments and "--dangerously-skip-permissions" not in arguments


def test_an_api_key_in_the_environment_never_reaches_the_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-not-the-plan")
    assert "ANTHROPIC_API_KEY" not in claude_code._environment()


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in CLI is a script with a shebang")
def test_a_turn_runs_the_cli_and_removes_the_token_file(
    tmp_data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = tmp_path / "claude"
    done = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    text = json.dumps({"type": "assistant", "message": {"id": "m", "content": [{"type": "text", "text": "ok"}]}})
    cli.write_text(f"#!{sys.executable}\nimport sys\nsys.stdin.read()\nprint({text!r})\nprint({done!r})\n")
    cli.chmod(0o755)
    monkeypatch.setenv("SAGEBOX_CLAUDE_BIN", str(cli))

    async def main() -> list[Any]:
        turns = claude_code.ClaudeCodeTurns()
        return [event async for event in turns.run("chat", "hi", "prompt", [_tool()], "sonnet", None)]

    assert [type(e) for e in asyncio.run(main())] == [TextDone]
    assert list((tmp_data_dir / "claude-code").iterdir()) == []


def test_without_the_cli_the_provider_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SAGEBOX_CLAUDE_BIN", str(tmp_path / "missing"))
    with pytest.raises(ProviderNotReady):
        get_provider("claude-code").session_provider(ProviderSettings(), None)
    assert asyncio.run(claude_code.account())["installed"] is False
