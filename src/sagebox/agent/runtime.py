"""The agent runtime: one chat turn on the GitHub Copilot SDK.

This is the only module that imports ``copilot``. The SDK drives a runtime process that talks to the model service, runs the tool
loop and loads skills; SageBox gives it nothing but its own tools (``available_tools`` is the custom tools plus the skill reader), a
deny-by-default permission handler, and a system prompt that replaces the runtime's own identity (docs/adr/0002-agent-runtime.md).

``ScriptedRuntime`` is the same interface with a fixed script, for tests and for the demo mode that needs no model.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from sagebox import paths
from sagebox.agent import claude_code
from sagebox.agent.claude_code import ClaudeCodeTurns
from sagebox.agent.events import AgentEvent, Custom, RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted
from sagebox.agent.prompt import IDENTITY, TONE
from sagebox.agent.providers.base import SessionProvider
from sagebox.agent.skills import skills_dir
from sagebox.agent.tools.base import AgentTool, as_text

log = logging.getLogger(__name__)

#: A run that has not finished after this long is aborted.
RUN_TIMEOUT = 600.0
#: Environment variables the runtime must not inherit, because it would sign in with them instead of the token the user gave.
_SCRUBBED_ENV = frozenset({"GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"})
#: SageBox's own settings (in server mode the paths of the password and key files) are none of the runtime's business.
_OWN_ENV_PREFIX = "SAGEBOX_"
#: With more tools than this the runtime defers the ones marked ``defer="auto"`` behind its tool search.
DEFER_TOOLS_ABOVE = 24
_HISTORY_MESSAGES = 20
_HISTORY_CHARS = 12_000
_HTTP_FAILURE = re.compile(r'"kind"\s*:\s*"http"\s*,\s*"status"\s*:\s*(\d{3})')
_HTTP_BODY = re.compile(r'"body"\s*:\s*"((?:[^"\\]|\\.)*)"')


class ServiceRefused(Exception):
    """The model service answered and said no. The runtime reports that as one long JSON-RPC error that carries the response
    headers; this keeps the HTTP status and the service's own words and drops the rest."""

    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(f"HTTP {status}" + (f": {detail}" if detail else ""))
        self.status = status
        self.detail = detail


def service_refusal(exc: BaseException) -> ServiceRefused | None:
    """The refusal inside an SDK error, or None when the error is not an HTTP answer of the model service."""
    text = str(exc)
    status = _HTTP_FAILURE.search(text)
    if status is None:
        return None
    detail = ""
    body = _HTTP_BODY.search(text)
    if body is not None:
        with contextlib.suppress(ValueError):
            detail = " ".join(str(json.loads(f'"{body.group(1)}"')).split())[:200]
    return ServiceRefused(int(status.group(1)), detail)


def _failure(exc: Exception, lead: str, code: str) -> RunFailed:
    """An SDK error as a failure the person can read: a refusal by the service in plain words, anything else with its type."""
    refusal = service_refusal(exc)
    if refusal is not None:
        return RunFailed(
            f"The model service refused the request ({refusal}).", "authorization" if refusal.status in (401, 403) else code
        )
    return RunFailed(f"{lead}: {type(exc).__name__}: {exc}", code)


@dataclass(frozen=True)
class RunRequest:
    chat_id: str
    prompt: str
    provider: SessionProvider
    tools: list[AgentTool]
    system_prompt: str
    #: Earlier ``(role, text)`` messages of the chat, oldest first. Used only when the runtime has neither a live nor a saved session
    #: for the chat.
    history: list[tuple[str, str]] = field(default_factory=list)
    #: The owner's pre-prompts, given once: with the first message of a session that starts from nothing.
    preamble: str = ""


class AgentRuntime(Protocol):
    def run(self, request: RunRequest) -> AsyncIterator[AgentEvent]: ...

    async def cancel(self, chat_id: str) -> None: ...

    async def forget(self, chat_id: str) -> None: ...

    async def list_models(self, provider: SessionProvider) -> list[str]: ...

    async def close(self) -> None: ...


# GitHub Copilot SDK ----------------------------------------------------------------------------------------------------


@dataclass
class _Live:
    key: str
    session: Any


class CopilotRuntime:
    def __init__(self) -> None:
        self._clients: dict[str | None, Any] = {}
        self._live: dict[str, _Live] = {}
        self._lock = asyncio.Lock()

    async def run(self, request: RunRequest) -> AsyncIterator[AgentEvent]:
        if request.provider.github_token not in self._clients:
            yield Custom(
                "sagebox.status",
                {"text": "Starting the agent runtime. The first start downloads it, about 150 MB, and can take a few minutes."},
            )
        try:
            live, fresh = await self._session(request)
        except Exception as exc:
            log.warning("agent session failed to start: %r", exc)
            yield _failure(exc, "The agent could not start", "start_failed")
            return

        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        names: dict[str, str] = {}

        def on_event(event: Any) -> None:
            for mapped in translate(event, names):
                loop.call_soon_threadsafe(queue.put_nowait, mapped)

        unsubscribe = live.session.on(on_event)
        finished = False
        try:
            async with asyncio.timeout(RUN_TIMEOUT):
                await live.session.send(_prompt_with_history(request) if fresh else request.prompt)
                while (item := await queue.get()) is not None:
                    yield item
                finished = True
        except TimeoutError:
            yield RunFailed(f"The agent did not finish within {int(RUN_TIMEOUT)} seconds and was stopped.", "timeout")
        except Exception as exc:
            log.warning("agent run failed: %r", exc)
            yield _failure(exc, "The agent stopped", "run_failed")
        finally:
            unsubscribe()
            if not finished:
                with contextlib.suppress(Exception):
                    await live.session.abort()

    async def cancel(self, chat_id: str) -> None:
        live = self._live.get(chat_id)
        if live is not None:
            with contextlib.suppress(Exception):
                await live.session.abort()

    async def forget(self, chat_id: str) -> None:
        """The chat is deleted: end its session and remove what the runtime saved of it. The saved files hold the conversation."""
        async with self._lock:
            await self._drop(chat_id)
            client = next(iter(self._clients.values()), None)
            if client is None:
                if not _saved_sessions(chat_id):
                    return  # nothing on disk, so there is no reason to start the runtime
                try:
                    client = await self._client(None)
                except Exception as exc:
                    log.warning("could not start the runtime to remove the saved sessions of chat %s: %r", chat_id, exc)
                    return
            await self._delete_saved(client, chat_id)

    async def list_models(self, provider: SessionProvider) -> list[str]:
        client = await self._client(provider.github_token)
        try:
            return sorted({str(model.id) for model in await client.list_models()})
        except Exception as exc:
            refusal = service_refusal(exc)
            if refusal is None:
                raise
            raise refusal from exc

    async def close(self) -> None:
        async with self._lock:
            for chat_id in list(self._live):
                await self._drop(chat_id)
            for client in self._clients.values():
                with contextlib.suppress(Exception):
                    await client.stop()
            self._clients.clear()

    # Sessions --------------------------------------------------------------------------------------------------------

    async def _client(self, github_token: str | None) -> Any:
        from copilot import CopilotClient

        existing = self._clients.get(github_token)
        if existing is not None:
            return existing
        env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_ENV and not k.startswith(_OWN_ENV_PREFIX)}
        env["COPILOT_TELEMETRY_DISABLED"] = "true"
        env.setdefault("COPILOT_CLI_EXTRACT_DIR", str(paths.runtime_cache_dir()))
        client = CopilotClient(
            mode="empty",
            base_directory=str(paths.copilot_home()),
            log_level="error",
            env=env,
            github_token=github_token,
            use_logged_in_user=False,
        )
        await client.start()
        self._clients[github_token] = client
        return client

    async def _session(self, request: RunRequest) -> tuple[_Live, bool]:
        key = _session_key(request)
        async with self._lock:
            live = self._live.get(request.chat_id)
            if live is not None and live.key == key:
                return live, False
            await self._drop(request.chat_id)
            client = await self._client(request.provider.github_token)
            session_id = _session_id(request.chat_id, key)
            session = await self._resume(client, session_id, request)
            fresh = session is None
            if session is None:
                await self._delete_saved(client, request.chat_id)  # what an earlier setup of this chat left behind
                session = await client.create_session(session_id=session_id, **_session_arguments(request))
            live = self._live[request.chat_id] = _Live(key, session)
            return live, fresh

    @staticmethod
    async def _resume(client: Any, session_id: str, request: RunRequest) -> Any | None:
        """The session the runtime saved for this chat and setup in an earlier run, or None if there is none or it will not open.
        The conversation then continues with every message, tool call and result, not with a text summary of them."""
        try:
            if await client.get_session_metadata(session_id) is None:
                return None
            return await client.resume_session(session_id, **_session_arguments(request))
        except Exception as exc:
            log.warning("could not resume the saved session of chat %s: %r", request.chat_id, exc)
            return None

    @staticmethod
    async def _delete_saved(client: Any, chat_id: str) -> None:
        try:
            for saved in await client.list_sessions():
                if str(saved.session_id).startswith(f"{chat_id}-"):
                    await client.delete_session(saved.session_id)
        except Exception as exc:
            log.warning("could not remove the saved sessions of chat %s: %r", chat_id, exc)

    async def _drop(self, chat_id: str) -> None:
        live = self._live.pop(chat_id, None)
        if live is not None:
            with contextlib.suppress(Exception):
                await live.session.disconnect()


def _session_key(request: RunRequest) -> str:
    """Changes when a live session can no longer serve the request: another model, key, tool set or prompt."""
    material = {
        "model": request.provider.model,
        "effort": request.provider.effort,
        "provider": request.provider.provider,
        "token": request.provider.github_token,
        "tools": sorted(t.name for t in request.tools),
        "prompt": request.system_prompt,
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True, default=str).encode()).hexdigest()


def _session_id(chat_id: str, key: str) -> str:
    """The runtime's name for the session of a chat: the chat and the setup it was made for. A saved session is found again after
    a restart, and a changed model, key or tool set never reopens the old one. The key is a hash, so no secret ends up in a name."""
    return f"{chat_id}-{key[:12]}"


def _saved_sessions(chat_id: str) -> list[Path]:
    """The folders where the runtime keeps its saved sessions of a chat, found without starting the runtime."""
    return list((paths.copilot_home() / "session-state").glob(f"{chat_id}-*"))


def _session_arguments(request: RunRequest) -> dict[str, Any]:
    from copilot import ToolSet

    skills = skills_dir()
    workdir = paths.copilot_home() / "work"
    workdir.mkdir(exist_ok=True)
    arguments: dict[str, Any] = {
        "on_permission_request": permission_policy(frozenset(t.name for t in request.tools)),
        "tools": [sdk_tool(t) for t in request.tools],
        "available_tools": ToolSet().add_custom("*").add_builtin("skill"),
        "system_message": {
            "mode": "customize",
            "sections": {
                "identity": {"action": "replace", "content": IDENTITY},
                "tone": {"action": "replace", "content": TONE},
                "code_change_rules": {"action": "remove"},
                "environment_context": {"action": "remove"},
                "guidelines": {"action": "remove"},
                "tool_instructions": {"action": _strip_unused_tool_notes},
            },
            "content": request.system_prompt,
        },
        "working_directory": str(workdir),
        "streaming": True,
        # The router tools of mikrotik-mcp are about 90 definitions; with tool search the model sees the few it needs, found by name.
        "tool_search": {"enabled": True, "defer_threshold": DEFER_TOOLS_ABOVE},
        "enable_skills": skills is not None,
        "skill_directories": [str(skills)] if skills is not None else [],
    }
    if request.provider.model:
        arguments["model"] = request.provider.model
    if request.provider.effort:
        arguments["reasoning_effort"] = request.provider.effort
    if request.provider.provider is not None:
        arguments["provider"] = request.provider.provider
    return arguments


def _strip_unused_tool_notes(content: str) -> str:
    """The runtime's tool notes also tell the model to prefer ``gh`` over MCP and how to search code. SageBox has neither; the
    list of skills in the same section stays."""
    for tag in ("gh_cli_preference", "code_search_tools"):
        content = re.sub(rf"<{tag}>.*?</{tag}>\s*", "", content, flags=re.DOTALL)
    return content


def sdk_tool(tool: AgentTool) -> Any:
    """An ``AgentTool`` as an SDK tool. The handler never raises: a crash becomes an error result the model can read."""
    from copilot import Tool, ToolInvocation, ToolResult

    async def handler(invocation: ToolInvocation) -> ToolResult:
        try:
            text = as_text(await tool.handler(dict(invocation.arguments or {})))
        except Exception as exc:
            log.exception("tool %s crashed", tool.name)
            text = f"Error: {tool.name} failed unexpectedly ({type(exc).__name__})."
        if text.startswith("Error: "):
            return ToolResult(text_result_for_llm=text, result_type="failure", error=text)
        return ToolResult(text_result_for_llm=text, result_type="success")

    return Tool(
        name=tool.name,
        description=tool.description,
        handler=handler,
        parameters=tool.parameters,
        skip_permission=True,
        defer=tool.defer,
    )


def permission_policy(allowed: frozenset[str]) -> Callable[[Any, Any], Any]:
    """Approve SageBox's own tools and nothing else. Shell, file, URL and MCP requests never reach a person; they are refused."""
    from copilot.rpc import PermissionDecisionApproveOnce, PermissionDecisionReject

    def decide(request: Any, _invocation: Any) -> Any:
        kind = getattr(getattr(request, "kind", None), "value", getattr(request, "kind", None))
        if kind == "custom-tool" and getattr(request, "tool_name", None) in allowed:
            return PermissionDecisionApproveOnce()
        log.info("agent permission request refused: %s", kind)
        return PermissionDecisionReject(feedback="SageBox does not allow this action. Use the tools you were given.")

    return decide


def translate(event: Any, names: dict[str, str]) -> list[AgentEvent | None]:
    """One SDK event as zero or more ``AgentEvent``; ``None`` marks the end of the run."""
    from copilot.session_events import (
        AssistantMessageData,
        AssistantMessageDeltaData,
        SessionErrorData,
        SessionIdleData,
        ToolExecutionCompleteData,
        ToolExecutionStartData,
    )

    data = event.data
    if isinstance(data, AssistantMessageDeltaData):
        if data.parent_tool_call_id or not data.delta_content:
            return []
        return [TextDelta(data.message_id, data.delta_content)]
    if isinstance(data, AssistantMessageData):
        if data.parent_tool_call_id:
            return []
        return [TextDone(data.message_id, data.content or "")]
    if isinstance(data, ToolExecutionStartData):
        names[data.tool_call_id] = data.tool_name
        arguments = data.arguments if isinstance(data.arguments, dict) else {}
        return [ToolStarted(data.tool_call_id, data.tool_name, arguments)]
    if isinstance(data, ToolExecutionCompleteData):
        return [ToolFinished(data.tool_call_id, names.get(data.tool_call_id, ""), bool(data.success), _result_text(data))]
    if isinstance(data, SessionErrorData):
        return [RunFailed(data.message or "The model service returned an error.", str(data.error_type or "") or None), None]
    if isinstance(data, SessionIdleData):
        return [None]
    return []


def _result_text(data: Any) -> str:
    if data.error is not None:
        return str(data.error.message or "")
    result = data.result
    if result is None:
        return ""
    return str(result.content or result.detailed_content or "")


def _prompt_with_history(request: RunRequest) -> str:
    """The first message of a new session: the owner's pre-prompts, then the earlier messages of the chat as text (so a chat
    survives a restart without a saved session), then the new one."""
    parts = [request.preamble] if request.preamble else []
    if not request.history:
        parts.append(request.prompt)
        return "\n\n".join(parts)
    lines: list[str] = []
    used = 0
    for role, text in reversed(request.history[-_HISTORY_MESSAGES:]):
        line = f"[{'person' if role == 'user' else 'you'}] {text.strip()}"
        if used + len(line) > _HISTORY_CHARS:
            break
        lines.append(line)
        used += len(line)
    earlier = "\n\n".join(reversed(lines))
    parts.append(f"This chat continues an earlier conversation. Earlier messages, oldest first:\n\n{earlier}")
    parts.append(f"New message from the person:\n{request.prompt}")
    return "\n\n".join(parts)


# Claude Code ------------------------------------------------------------------------------------------------------------


class RoutingRuntime:
    """The Copilot SDK for every provider except the Claude plan, which runs on the person's own Claude Code."""

    def __init__(self, copilot: AgentRuntime | None = None) -> None:
        self._copilot = copilot or CopilotRuntime()
        self._claude = ClaudeCodeTurns()

    async def run(self, request: RunRequest) -> AsyncIterator[AgentEvent]:
        if not _is_claude(request.provider):
            async for event in self._copilot.run(request):
                yield event
            return
        async for event in self._claude.run(
            request.chat_id,
            _prompt_with_history(request),  # every turn of Claude Code is a new session
            request.system_prompt,
            request.tools,
            request.provider.model,
            request.provider.effort,
        ):
            yield event

    async def cancel(self, chat_id: str) -> None:
        await self._claude.cancel(chat_id)
        await self._copilot.cancel(chat_id)

    async def forget(self, chat_id: str) -> None:
        await self._copilot.forget(chat_id)  # Claude Code saves nothing, so only the Copilot runtime has files of a chat

    async def list_models(self, provider: SessionProvider) -> list[str]:
        if _is_claude(provider):
            return [m["id"] for m in await claude_code.models()]
        return await self._copilot.list_models(provider)

    async def close(self) -> None:
        await self._copilot.close()


def _is_claude(provider: SessionProvider) -> bool:
    return provider.extra.get("runtime") == "claude-code"


# Scripted runtime --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Say:
    text: str


@dataclass(frozen=True)
class Call:
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Fail:
    message: str
    code: str | None = None


Step = Say | Call | Fail
Script = Callable[[RunRequest], Sequence[Step]]


class ScriptedRuntime:
    """Plays a fixed script: say something, call one of the request's tools, fail. No model, no network."""

    def __init__(self, script: Script) -> None:
        self._script = script
        self.requests: list[RunRequest] = []
        self.cancelled: list[str] = []
        self.forgotten: list[str] = []

    async def run(self, request: RunRequest) -> AsyncIterator[AgentEvent]:
        self.requests.append(request)
        tools = {t.name: t for t in request.tools}
        for index, step in enumerate(self._script(request)):
            if isinstance(step, Say):
                message_id = f"m{len(self.requests)}-{index}"
                for word in step.text.split(" "):
                    yield TextDelta(message_id, word + " ")
                    await asyncio.sleep(0)
                yield TextDone(message_id, step.text + " ")
            elif isinstance(step, Call):
                call_id = f"c{len(self.requests)}-{index}"
                yield ToolStarted(call_id, step.tool, step.arguments)
                tool = tools.get(step.tool)
                result = as_text(await tool.handler(step.arguments)) if tool else f"Error: no tool named {step.tool}."
                yield ToolFinished(call_id, step.tool, not result.startswith("Error: "), result)
            else:
                yield RunFailed(step.message, step.code)
                return

    async def cancel(self, chat_id: str) -> None:
        self.cancelled.append(chat_id)

    async def forget(self, chat_id: str) -> None:
        self.forgotten.append(chat_id)

    async def list_models(self, provider: SessionProvider) -> list[str]:
        return [provider.model or "scripted"]

    async def close(self) -> None:
        return None


def echo_script(request: RunRequest) -> list[Step]:
    """The demo mode's fallback: it describes itself and shows one real tool call."""
    steps: list[Step] = [Say("This is the SageBox demo assistant. It runs without a model and can only read the demo routers.")]
    if any(t.name == "list_routers" for t in request.tools):
        steps.append(Call("list_routers"))
    steps.append(Say(f"You wrote {len(request.prompt)} characters. Add a provider in Settings to talk to a real model."))
    return steps


__all__ = [
    "AgentRuntime",
    "Call",
    "CopilotRuntime",
    "Fail",
    "RoutingRuntime",
    "RunRequest",
    "Say",
    "ScriptedRuntime",
    "ServiceRefused",
    "echo_script",
    "service_refusal",
]
