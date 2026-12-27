"""One chat turn on the person's own Claude Code CLI, so it counts against their Claude plan.

SageBox never signs in for anyone and never reads, stores or passes on a Claude credential. It runs the unmodified ``claude``
program the person installed; signing in happens in that program, through Anthropic's own page (docs/provider-auth.md). The model
gets SageBox's tools and nothing else: the built-in tools are switched off, the person's Claude Code settings, hooks, plugins and
MCP servers are not loaded, and the tools are served to the CLI by a loopback MCP server that lives for one turn.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import secrets
import shutil
import tempfile
from collections import deque
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from sagebox import paths
from sagebox.agent.events import AgentEvent, RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted
from sagebox.agent.mcp_http import SERVER_NAME, ToolServer
from sagebox.agent.prompt import IDENTITY, TONE
from sagebox.agent.skills import list_skills, skills_dir

log = logging.getLogger(__name__)

RUN_TIMEOUT = 600.0
_STATUS_TIMEOUT = 20.0
_LOGIN_TIMEOUT = 300.0
_PREFIX = f"mcp__{SERVER_NAME}__"
#: The aliases the CLI resolves to the newest model of each family that the plan includes.
MODELS = ["sonnet", "opus", "haiku"]
#: With these set the CLI would bill an API key or talk to another server instead of using the person's plan.
_SCRUBBED_ENV = frozenset(
    {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"}
)
#: A desktop launcher often has a short PATH, so the usual install places are looked at as well.
_FALLBACK_PATHS = ("~/.local/bin/claude", "~/.claude/local/claude", "/usr/local/bin/claude", "/opt/homebrew/bin/claude")
_MISSING = "Claude Code is not installed. Install it from https://code.claude.com/docs/en/setup, then sign in."


def find_cli() -> str | None:
    override = os.environ.get("SAGEBOX_CLAUDE_BIN")
    if override:
        return override if Path(override).is_file() else None
    found = shutil.which("claude")
    if found:
        return found
    return next((str(p) for p in (Path(f).expanduser() for f in _FALLBACK_PATHS) if p.is_file()), None)


def _environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_ENV}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


async def account() -> dict[str, Any]:
    """Whether the CLI is there and signed in. The account's name and address are deliberately not passed on."""
    cli = find_cli()
    if cli is None:
        return {"installed": False, "signed_in": False, "plan": None, "message": _MISSING}
    try:
        process = await asyncio.create_subprocess_exec(
            cli, "auth", "status", "--json", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=_environment()
        )
        output, _ = await asyncio.wait_for(process.communicate(), _STATUS_TIMEOUT)
        status = json.loads(output)
    except (OSError, ValueError, TimeoutError) as exc:
        return {
            "installed": True,
            "signed_in": False,
            "plan": None,
            "message": f"Claude Code did not answer ({type(exc).__name__}).",
        }
    if not status.get("loggedIn"):
        return {"installed": True, "signed_in": False, "plan": None, "message": "Claude Code is not signed in."}
    plan = str(status.get("subscriptionType") or "") if status.get("authMethod") == "claude.ai" else ""
    message = (
        f"Signed in with your Claude {plan.capitalize()} plan."
        if plan
        else "Claude Code is signed in without a Claude plan, so use is billed as that sign-in says."
    )
    return {"installed": True, "signed_in": True, "plan": plan or None, "message": message}


_logins: set[asyncio.Task[None]] = set()


async def start_login() -> None:
    """Open Anthropic's own sign-in page through the CLI. SageBox sees neither the password nor the token."""
    cli = find_cli()
    if cli is None:
        raise FileNotFoundError(_MISSING)
    if _logins:
        return
    process = await asyncio.create_subprocess_exec(
        cli,
        "auth",
        "login",
        "--claudeai",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        env=_environment(),
    )

    async def wait() -> None:
        try:
            await asyncio.wait_for(process.wait(), _LOGIN_TIMEOUT)
        finally:
            if process.returncode is None:
                process.kill()

    task = asyncio.create_task(wait())
    _logins.add(task)
    task.add_done_callback(_logins.discard)


def command(cli: str, *, system_prompt: str, mcp_config: Path, model: str | None, effort: str | None) -> list[str]:
    arguments = [
        cli,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--no-session-persistence",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--mcp-config",
        str(mcp_config),
        "--tools",
        "ToolSearch",
        "--allowedTools",
        f"ToolSearch,{_PREFIX}*",
        "--permission-mode",
        "dontAsk",
        "--disable-slash-commands",
        "--no-chrome",
        "--system-prompt",
        system_prompt,
    ]
    if model:
        arguments += ["--model", model]
    if effort:
        arguments += ["--effort", effort]
    return arguments


def full_system_prompt(system_prompt: str) -> str:
    """The CLI has no skill loader here, so the model is told which skills exist and opens them with ``read_skill_file``."""
    parts = [IDENTITY, TONE, system_prompt]
    root = skills_dir()
    if root is not None:
        parts.append(
            "RouterOS knowledge is bundled as skills. Before RouterOS work, open the matching one with read_skill_file "
            f"(path SKILL.md). Skills: {', '.join(list_skills(root))}."
        )
    return "\n\n".join(parts)


class Translator:
    """The CLI's stream-json lines as ``AgentEvent``s. ``finished`` turns true at the result line."""

    def __init__(self) -> None:
        self.finished = False
        self._message = ""
        self._open: dict[str, deque[str]] = {}
        self._names: dict[str, str] = {}
        self._count = 0

    def feed(self, line: dict[str, Any]) -> list[AgentEvent]:
        if line.get("parent_tool_use_id"):
            return []
        kind = line.get("type")
        if kind == "stream_event":
            return self._stream(line.get("event") or {})
        if kind == "assistant":
            return self._assistant(line)
        if kind == "user":
            return self._results(line)
        if kind == "result":
            return self._result(line)
        return []

    def _stream(self, event: dict[str, Any]) -> list[AgentEvent]:
        if event.get("type") == "message_start":
            self._message = str(event.get("message", {}).get("id", ""))
            return []
        delta = event.get("delta") or {}
        if event.get("type") != "content_block_delta" or delta.get("type") != "text_delta" or not delta.get("text"):
            return []
        key = f"{self._message}-{event.get('index', 0)}"
        waiting = self._open.setdefault(self._message, deque())
        if key not in waiting:
            waiting.append(key)
        return [TextDelta(key, str(delta["text"]))]

    def _assistant(self, line: dict[str, Any]) -> list[AgentEvent]:
        message = line.get("message") or {}
        if line.get("error"):
            return []  # the result line says the same and ends the turn
        events: list[AgentEvent] = []
        for block in message.get("content") or []:
            if block.get("type") == "text" and block.get("text"):
                waiting = self._open.get(str(message.get("id", "")))
                self._count += 1
                key = waiting.popleft() if waiting else f"{message.get('id', 'm')}-done{self._count}"
                events.append(TextDone(key, str(block["text"])))
            elif block.get("type") == "tool_use" and str(block.get("name", "")).startswith(_PREFIX):
                name = str(block["name"]).removeprefix(_PREFIX)
                self._names[str(block["id"])] = name
                events.append(ToolStarted(str(block["id"]), name, dict(block.get("input") or {})))
        return events

    def _results(self, line: dict[str, Any]) -> list[AgentEvent]:
        content = (line.get("message") or {}).get("content")
        events: list[AgentEvent] = []
        for block in content if isinstance(content, list) else []:
            call_id = str(block.get("tool_use_id", ""))
            if block.get("type") != "tool_result" or call_id not in self._names:
                continue
            body = block.get("content")
            if isinstance(body, list):
                body = "\n".join(str(part.get("text", "")) for part in body if isinstance(part, dict))
            events.append(ToolFinished(call_id, self._names[call_id], not block.get("is_error"), str(body or "")))
        return events

    def _result(self, line: dict[str, Any]) -> list[AgentEvent]:
        self.finished = True
        if not line.get("is_error") and line.get("subtype") == "success":
            return []
        text = " ".join(str(line.get("result") or line.get("subtype") or "unknown error").split())[:300]
        refused = line.get("api_error_status") in (401, 403) or "/login" in text
        return [RunFailed(f"Claude Code stopped: {text}", "authorization" if refused else "run_failed")]


class ClaudeCodeTurns:
    """Runs turns and keeps the running processes, so a turn can be cancelled. Each turn is a fresh CLI process."""

    def __init__(self) -> None:
        self._running: dict[str, asyncio.subprocess.Process] = {}

    async def run(
        self, chat_id: str, prompt: str, system_prompt: str, tools: list[Any], model: str | None, effort: str | None
    ) -> AsyncIterator[AgentEvent]:
        cli = find_cli()
        if cli is None:
            yield RunFailed(_MISSING, "provider_not_ready")
            return
        workdir = paths.data_dir() / "claude-code"
        workdir.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(32)
        async with ToolServer(tools, token) as server:
            # A file only this user can read: the command line of a process is visible to other users, this is not.
            with tempfile.NamedTemporaryFile("w", dir=workdir, suffix=".json", delete=False) as handle:
                json.dump(server.client_config(), handle)
            config = Path(handle.name)
            try:
                async for event in self._turn(
                    chat_id,
                    command(cli, system_prompt=full_system_prompt(system_prompt), mcp_config=config, model=model, effort=effort),
                    prompt,
                    workdir,
                ):
                    yield event
            finally:
                config.unlink(missing_ok=True)

    async def _turn(self, chat_id: str, arguments: list[str], prompt: str, workdir: Path) -> AsyncIterator[AgentEvent]:
        try:
            process = await asyncio.create_subprocess_exec(
                *arguments,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=workdir,
                env=_environment(),
                limit=16 * 1024 * 1024,
            )
        except OSError as exc:
            yield RunFailed(f"Claude Code could not start: {exc}", "start_failed")
            return
        assert process.stdin and process.stdout and process.stderr
        self._running[chat_id] = process
        errors = asyncio.create_task(process.stderr.read())
        translator = Translator()
        try:
            async with asyncio.timeout(RUN_TIMEOUT):
                process.stdin.write(prompt.encode())
                await process.stdin.drain()
                process.stdin.close()
                while not translator.finished and (raw := await process.stdout.readline()):
                    try:
                        line = json.loads(raw)
                    except ValueError:
                        continue
                    for event in translator.feed(line):
                        yield event
                if not translator.finished:
                    await process.wait()
                    detail = " ".join((await errors).decode(errors="replace").split())[-300:]
                    if process.returncode and process.returncode > 0:
                        yield RunFailed(f"Claude Code stopped: {detail or f'exit code {process.returncode}'}", "run_failed")
        except TimeoutError:
            yield RunFailed(f"The agent did not finish within {int(RUN_TIMEOUT)} seconds and was stopped.", "timeout")
        finally:
            self._running.pop(chat_id, None)
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
            errors.cancel()

    async def cancel(self, chat_id: str) -> None:
        process = self._running.get(chat_id)
        if process is not None and process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
