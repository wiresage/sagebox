"""The router tools of mikrotik-mcp, handed to the agent as read-only tools.

SageBox is the MCP client here: it runs mikrotik-mcp as a child process (``mcp_child``), lists its tools and re-exposes the ones that
only read as ``AgentTool`` objects, so the runtime never talks to the child and every result passes SageBox's redaction first.
Three layers keep the model from changing a router through this path:

1. the child runs in read-only mode, so mikrotik-mcp registers no tool that is not annotated as reading;
2. only tools with a reading name (``get_``, ``list_`` and a few more) are exposed, and a short list is held back by name because
   mikrotik-mcp 0.26.2 annotates ``clear_logs`` as read-only (see docs/security.md);
3. a change reaches a router only through the change engine, after a person approved the exact commands.

Routers whose SSH host key SageBox has not pinned are not given to the child at all.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from sagebox import paths
from sagebox.agent.mcp_child import ENV_PINS, known_hosts_name
from sagebox.agent.tools.base import AgentTool, error, limit_text
from sagebox.secrets.redaction import redact_text

if TYPE_CHECKING:
    from sagebox.state import AppState

log = logging.getLogger(__name__)

#: Tool names that read. Anything else mikrotik-mcp lists is not exposed, whatever its annotation says.
READ_PREFIXES = ("get_", "list_", "search_", "check_", "test_")
#: Read-looking tools held back: ``clear_logs`` is annotated read-only by mikrotik-mcp 0.26.2 but deletes the log (the prefix rule
#: already drops it; it stays here so the reason is written down), ``monitor_logs`` streams, ``scan_wireless_networks`` drives the
#: radio, ``export_section`` dumps configuration, ``list_devices`` repeats ``list_routers``, ``safe_mode_status`` is for mikrotik-mcp's own
#: Safe Mode session.
HELD_BACK = frozenset(
    {"clear_logs", "monitor_logs", "scan_wireless_networks", "export_section", "list_devices", "safe_mode_status"}
)
START_TIMEOUT = 60.0
CALL_TIMEOUT = 90.0


def exposed(name: str) -> bool:
    return name.startswith(READ_PREFIXES) and name not in HELD_BACK


def child_command() -> list[str]:
    """How to start the child: the frozen app is its own interpreter, a source tree runs the module."""
    if getattr(sys, "frozen", False):
        # The windowed executable has no standard streams to speak MCP on; the build ships a console twin next to it.
        twin = Path(sys.executable).with_name("sagebox-cli" + Path(sys.executable).suffix)
        return [str(twin if twin.is_file() else sys.executable), "mcp-mikrotik"]
    return [sys.executable, "-m", "sagebox", "mcp-mikrotik"]


def child_environment(state: AppState) -> dict[str, str]:
    """The environment of the child, or an empty dict when no router is ready for it. Held in memory, never written to disk."""
    devices: list[dict[str, Any]] = []
    pins: dict[str, str] = {}
    for router in state.inventory.list():
        if not router.host_key_fingerprint:
            continue
        devices.append(
            {
                "title": router.title,
                "host": router.host,
                "port": router.port,
                "username": router.username,
                "password": state.inventory.password(router.id),
                "tags": router.tags,
                "region": router.region,
                "allow_ssh_agent": False,
            }
        )
        pins[known_hosts_name(router.host, router.port)] = router.host_key_fingerprint
    if not devices:
        return {}
    return {"MIKROTIK_INVENTORY": json.dumps(devices), ENV_PINS: json.dumps(pins)}


async def probe(command: Sequence[str] | None = None) -> list[str]:
    """Start the child with a throwaway router and return the tool names the agent would get. The self-test uses it to prove that
    the child starts in an installed or frozen app, where there is no separate Python to run it."""
    cmd = list(command) if command else child_command()
    inventory = [{"title": "probe", "host": "192.0.2.1", "username": "probe", "password": "probe"}]
    params = StdioServerParameters(
        command=cmd[0], args=cmd[1:], env={"MIKROTIK_INVENTORY": json.dumps(inventory), ENV_PINS: "{}"}
    )
    with open(os.devnull, "w", encoding="utf-8") as errlog:
        async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            listing = await asyncio.wait_for(session.list_tools(), START_TIMEOUT)
    return [tool.name for tool in listing.tools if exposed(tool.name)]


def agent_tools(
    listing: Sequence[types.Tool], call: Callable[[str, dict[str, Any]], Any], redact: Callable[[str], str]
) -> list[AgentTool]:
    """Wrap the tools that read. ``call`` runs one tool and returns its text; ``redact`` masks secrets in the result."""
    tools: list[AgentTool] = []
    for tool in listing:
        if not exposed(tool.name):
            continue

        async def handler(args: dict[str, Any], _name: str = tool.name) -> str:
            text = await call(_name, args)
            return limit_text(redact(text))

        tools.append(
            AgentTool(
                name=tool.name,
                description=(tool.description or tool.name).strip(),
                parameters=dict(tool.input_schema) or {"type": "object", "properties": {}},
                handler=handler,
                defer="auto",
            )
        )
    return tools


class McpBridge:
    def __init__(self, state: AppState, *, command: Sequence[str] | None = None) -> None:
        self._state = state
        self._command = list(command) if command else child_command()
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._session: ClientSession | None = None
        self._tools: list[AgentTool] = []
        self._signature = ""
        self._lock = asyncio.Lock()

    async def tools(self) -> list[AgentTool]:
        """The router tools, starting the child when needed and restarting it when the router list changed."""
        async with self._lock:
            env = child_environment(self._state)
            if not env:
                await self._shutdown()
                return []
            signature = hashlib.sha256(json.dumps(env, sort_keys=True).encode()).hexdigest()
            if signature != self._signature or self._task is None or self._task.done():
                await self._shutdown()
                await self._start(env)
                self._signature = signature
            return list(self._tools)

    async def close(self) -> None:
        async with self._lock:
            await self._shutdown()

    async def _start(self, env: dict[str, str]) -> None:
        ready: asyncio.Future[Sequence[types.Tool]] = asyncio.get_running_loop().create_future()
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._run(env, ready, self._stop), name="mikrotik-mcp")
        try:
            listing = await asyncio.wait_for(asyncio.shield(ready), START_TIMEOUT)
        except BaseException:
            await self._shutdown()
            raise
        self._tools = agent_tools(listing, self._call, lambda text: redact_text(text, self._state.redactor.secrets))

    async def _shutdown(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        self._session = None
        self._tools = []
        self._signature = ""
        if task is not None:
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(task, 10)

    async def _run(self, env: dict[str, str], ready: asyncio.Future[Sequence[types.Tool]], stop: asyncio.Event) -> None:
        # One task owns the whole connection: anyio scopes must be left by the task that entered them.
        params = StdioServerParameters(command=self._command[0], args=self._command[1:], env=env)
        log_path = _log_path()
        try:
            with log_path.open("w", encoding="utf-8") as errlog:
                async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as session:
                    await session.initialize()
                    listing = await session.list_tools()
                    self._session = session
                    if not ready.done():
                        ready.set_result(listing.tools)
                    await stop.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(RuntimeError(f"The router tools did not start ({type(exc).__name__}). See {log_path.name}."))
            if not isinstance(exc, asyncio.CancelledError):
                log.warning("mikrotik-mcp child ended: %r", exc)
        finally:
            self._session = None

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        session = self._session
        if session is None:
            return error("The router tools are not running. Try again.")
        try:
            result = await asyncio.wait_for(session.call_tool(name, arguments), CALL_TIMEOUT)
        except TimeoutError:
            return error(f"{name} took longer than {int(CALL_TIMEOUT)} seconds.")
        except Exception as exc:
            return error(f"{name} failed: {type(exc).__name__}")
        if not isinstance(result, types.CallToolResult):
            return error(f"{name} needs input that SageBox cannot give.")
        text = "\n".join(part.text for part in result.content if isinstance(part, types.TextContent))
        return error(text or "the call failed") if result.is_error else text


def _log_path() -> Path:
    logs = paths.data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    return logs / "mcp-mikrotik.log"
