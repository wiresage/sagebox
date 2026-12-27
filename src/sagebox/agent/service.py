"""The agent as the rest of the app sees it: provider settings, chats, and the tool plane, wired together."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sagebox.agent.chat import ChatService, ToolBox
from sagebox.agent.config import AgentConfig
from sagebox.agent.demo import demo_script
from sagebox.agent.instructions import PromptService
from sagebox.agent.mcp_bridge import McpBridge
from sagebox.agent.runtime import AgentRuntime, RoutingRuntime, ScriptedRuntime
from sagebox.inventory import RouterNotFound

if TYPE_CHECKING:
    from sagebox.state import AppState

log = logging.getLogger(__name__)

#: A server ships no Claude Code and no sign-in (docs/provider-auth.md: the terms for offering it to others are not settled).
CLAUDE_ON_SERVER = (
    "The Claude plan provider runs the Claude Code program on your own computer. It is not available on a SageBox server, "
    "which ships no Claude Code and no sign-in. Pick another provider, or run SageBox from source on your computer."
)


@dataclass
class AgentService:
    config: AgentConfig
    chats: ChatService
    runtime: AgentRuntime
    bridge: McpBridge | None
    prompts: PromptService

    async def aclose(self) -> None:
        """Stop the runtime and the router tool process. Called on the event loop that started them."""
        if self.bridge is not None:
            await self.bridge.close()
        await self.runtime.close()


def build_agent_service(state: AppState, *, runtime: AgentRuntime | None = None, bridge: McpBridge | None = None) -> AgentService:
    """The demo mode gets the scripted runtime (no model, no network) and no router tool process."""
    from sagebox.agent.tools import native_tools
    from sagebox.agent.tools.changes import change_tools
    from sagebox.agent.tools.ui import ui_tools

    if bridge is None and not state.demo:
        bridge = McpBridge(state)
    demo_assistant = runtime is None and state.demo
    runtime = runtime or (ScriptedRuntime(demo_script) if state.demo else RoutingRuntime())
    config = AgentConfig(state.db, state.secrets, {"claude-code": CLAUDE_ON_SERVER} if state.auth is not None else None)
    prompts = PromptService(state.db)

    async def tools(chat_id: str) -> ToolBox:
        native = [*native_tools(state), *ui_tools()]
        if state.changes is not None:
            native = [*native, *change_tools(state.changes, chat_id)]
        warnings: list[str] = []
        routed = []
        if bridge is not None:
            try:
                taken = {tool.name for tool in native}
                routed = [tool for tool in await bridge.tools() if tool.name not in taken]
            except Exception as exc:
                log.warning("router tools unavailable: %r", exc)
                warnings.append(
                    f"The router tools of mikrotik-mcp did not start ({exc}). Only SageBox's own read tools are available."
                )
        return ToolBox([*native, *routed], warnings)

    def router_title(router_id: str) -> str | None:
        try:
            return state.inventory.get(router_id).title
        except RouterNotFound:
            return None

    chats = ChatService(
        db=state.db,
        redactor=state.redactor,
        config=config,
        runtime=runtime,
        tools=tools,
        router_title=router_title,
        needs_provider=not demo_assistant,
        instructions=prompts.current,
    )
    return AgentService(config=config, chats=chats, runtime=runtime, bridge=bridge, prompts=prompts)
