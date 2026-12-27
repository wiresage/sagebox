"""SageBox's agent tools as a Model Context Protocol server on loopback, for a runtime that is a separate program.

It speaks the smallest part of MCP's streamable HTTP transport that a client needs: JSON requests over POST with JSON answers.
It listens on 127.0.0.1 on a free port, accepts only the bearer token made for this run, and closes when the run ends.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
from typing import Any

from sagebox.agent.tools.base import AgentTool, as_text

log = logging.getLogger(__name__)

SERVER_NAME = "sagebox"
_PROTOCOL = "2025-06-18"
_MAX_BODY = 1_000_000
_REASONS = {200: "OK", 202: "Accepted", 400: "Bad Request", 401: "Unauthorized", 405: "Method Not Allowed", 413: "Too Large"}


class ToolServer:
    def __init__(self, tools: list[AgentTool], token: str) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._token = token
        self._server: asyncio.Server | None = None
        self.url = ""

    async def __aenter__(self) -> ToolServer:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}/mcp"
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._server is not None:
            self._server.close()

    def client_config(self) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}"}
        return {"mcpServers": {SERVER_NAME: {"type": "http", "url": self.url, "headers": headers}}}

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            status, body = await self._answer(reader)
            data = b"" if body is None else json.dumps(body).encode()
            head = (
                f"HTTP/1.1 {status} {_REASONS[status]}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n"
            )
            writer.write(head.encode() + data)
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, ValueError) as exc:
            log.debug("tool server request dropped: %r", exc)
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()

    async def _answer(self, reader: asyncio.StreamReader) -> tuple[int, Any]:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        method = head[0].split(" ", 1)[0]
        headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in head[1:] if line)}
        if not hmac.compare_digest(headers.get("authorization", "").encode(), f"Bearer {self._token}".encode()):
            return 401, None
        if method != "POST":
            return 405, None
        length = int(headers.get("content-length", "0"))
        if not 0 < length <= _MAX_BODY:
            return 413, None
        message = json.loads(await reader.readexactly(length))
        if not isinstance(message, dict):
            return 400, None
        if "id" not in message:
            return 202, None
        return 200, await self._reply(message)

    async def _reply(self, message: dict[str, Any]) -> dict[str, Any]:
        answer: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
        method = message.get("method")
        params = message.get("params") or {}
        if method == "initialize":
            answer["result"] = {
                "protocolVersion": params.get("protocolVersion", _PROTOCOL),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": "1"},
            }
        elif method == "ping":
            answer["result"] = {}
        elif method == "tools/list":
            answer["result"] = {"tools": [_describe(tool) for tool in self._tools.values()]}
        elif method == "tools/call" and params.get("name") in self._tools:
            text = await self._call(self._tools[params["name"]], params.get("arguments") or {})
            answer["result"] = {"content": [{"type": "text", "text": text}], "isError": text.startswith("Error: ")}
        else:
            answer["error"] = {"code": -32601, "message": f"SageBox does not offer {method}."}
        return answer

    @staticmethod
    async def _call(tool: AgentTool, arguments: dict[str, Any]) -> str:
        try:
            return as_text(await tool.handler(dict(arguments)))
        except Exception as exc:
            log.exception("tool %s crashed", tool.name)
            return f"Error: {tool.name} failed unexpectedly ({type(exc).__name__})."


def _describe(tool: AgentTool) -> dict[str, Any]:
    described: dict[str, Any] = {"name": tool.name, "description": tool.description, "inputSchema": tool.parameters}
    if tool.defer == "never":
        described["_meta"] = {"anthropic/alwaysLoad": True}
    return described
