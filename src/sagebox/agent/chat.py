"""Chats: stored in SQLite, run through the agent runtime, streamed as AG-UI events.

The service owns what the runtime must not: which provider and key a run uses, redaction of everything that goes to or comes back
from a model, the tools a run may call, the owner's prompts a chat started with, and the stored history. The runtime only turns a
``RunRequest`` into events.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from ag_ui.core import BaseEvent

from sagebox.agent.config import AgentConfig
from sagebox.agent.events import AgentEvent, Custom, RunFailed, TextDelta, TextDone, ToolFinished, ToolStarted, WireEncoder
from sagebox.agent.instructions import Instructions
from sagebox.agent.prompt import preamble, system_prompt
from sagebox.agent.providers import ProviderNotReady, SessionProvider, get_provider
from sagebox.agent.runtime import AgentRuntime, RunRequest
from sagebox.agent.tools.base import AgentTool, ToolOutput, limit_text
from sagebox.db import Database
from sagebox.db.database import utcnow_precise
from sagebox.secrets.redaction import Redactor

log = logging.getLogger(__name__)

#: What a stored tool result keeps. The model saw the full text; the history only needs enough to show what happened.
_STORED_RESULT_CHARS = 4_000
_TITLE_CHARS = 60
_MAX_PROMPT_CHARS = 20_000


class ChatNotFound(LookupError):
    pass


class ChatBusy(RuntimeError):
    """A run is already in progress in this chat."""


@dataclass
class ToolBox:
    tools: list[AgentTool]
    #: Things the person should know about, for example that the router tools did not start.
    warnings: list[str] = field(default_factory=list)


#: Builds the tools for one chat (some need to know which chat they act for).
ToolSource = Callable[[str], Awaitable[ToolBox]]


class ChatService:
    def __init__(
        self,
        *,
        db: Database,
        redactor: Redactor,
        config: AgentConfig,
        runtime: AgentRuntime,
        tools: ToolSource,
        router_title: Callable[[str], str | None] = lambda _id: None,
        needs_provider: bool = True,
        instructions: Callable[[], Instructions] = Instructions,
    ) -> None:
        self._db = db
        self._redactor = redactor
        self._config = config
        self._runtime = runtime
        self._tools = tools
        self._router_title = router_title
        #: The owner's prompts as they are now.
        self._instructions = instructions
        #: False for the demo assistant, which runs no model and so needs no key.
        self._needs_provider = needs_provider
        self._running: set[str] = set()
        #: What tools of a chat's current run want to show the person, drained into the event stream.
        self._surfaces: dict[str, list[Custom]] = {}

    # Stored chats ----------------------------------------------------------------------------------------------------

    def create(self, title: str | None = None) -> dict[str, Any]:
        chat_id = uuid.uuid4().hex[:12]
        provider_id = self._config.active()
        now = utcnow_precise()
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO chat_sessions (id, title, provider, model, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    chat_id,
                    (title or "New chat").strip()[:_TITLE_CHARS],
                    provider_id,
                    self._config.settings(provider_id).model,
                    now,
                    now,
                ),
            )
        return self._summary(chat_id)

    def summaries(self) -> list[dict[str, Any]]:
        with self._db.connect() as conn:
            rows = conn.execute("SELECT id FROM chat_sessions ORDER BY updated_at DESC, rowid DESC").fetchall()
        current = self._current()
        return [self._summary(row["id"], current) for row in rows]

    def get(self, chat_id: str) -> dict[str, Any]:
        summary = self._summary(chat_id)
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT id, role, content, tool_name, payload, created_at FROM chat_messages WHERE session_id = ? ORDER BY id",
                (chat_id,),
            ).fetchall()
        messages = [{**dict(row), "payload": json.loads(row["payload"]) if row["payload"] else None} for row in rows]
        return {**summary, "messages": messages}

    def delete(self, chat_id: str) -> None:
        self._summary(chat_id)
        self._surfaces.pop(chat_id, None)
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM chat_sessions WHERE id = ?", (chat_id,))

    def rewind(self, chat_id: str, message_id: int, *, inclusive: bool) -> dict[str, Any]:
        """Cut the chat back to an earlier point: remove the messages after ``message_id``, and that one too when ``inclusive``."""
        self._summary(chat_id)
        if chat_id in self._running:
            raise ChatBusy("The assistant is still answering in this chat.")
        comparison = ">=" if inclusive else ">"
        with self._db.transaction() as conn:
            conn.execute(f"DELETE FROM chat_messages WHERE session_id = ? AND id {comparison} ?", (chat_id, message_id))
        return self.get(chat_id)

    def is_running(self, chat_id: str) -> bool:
        return chat_id in self._running

    async def forget(self, chat_id: str) -> None:
        await self._runtime.forget(chat_id)

    async def cancel(self, chat_id: str) -> None:
        await self._runtime.cancel(chat_id)

    # A run -----------------------------------------------------------------------------------------------------------

    async def run(self, chat_id: str, text: str, router_id: str | None = None) -> AsyncIterator[BaseEvent]:
        """One turn: store the message, run the agent, store and stream what it does. Yields AG-UI events."""
        self._summary(chat_id)
        if chat_id in self._running:
            raise ChatBusy("The assistant is still answering in this chat.")
        text = self._redactor.text(text.strip())[:_MAX_PROMPT_CHARS]
        encoder = WireEncoder(chat_id)
        self._running.add(chat_id)
        try:
            for wire in encoder.started():
                yield wire
            async for event in self._events(chat_id, text, router_id):
                for wire in encoder.encode(event):
                    yield wire
        finally:
            self._running.discard(chat_id)
        for wire in encoder.finished():
            yield wire

    async def _events(self, chat_id: str, text: str, router_id: str | None) -> AsyncIterator[AgentEvent]:
        if not text:
            yield RunFailed("The message is empty.", "empty")
            return
        provider_id = self._config.active()
        provider = get_provider(provider_id)
        chosen = self._config.settings(provider_id)
        history = self._history(chat_id)
        instructions = self._instructions_of(chat_id, started=bool(history))
        self._add_message(chat_id, "user", text)
        self._touch(chat_id, provider_id, chosen.model, title_from=text)
        secret = self._config.secret(provider_id)
        if secret:
            self._redactor.add(secret)
        try:
            session_provider = (
                self._config.session_provider(provider_id, chosen, secret)
                if self._needs_provider
                else SessionProvider(model=None)
            )
        except ProviderNotReady as exc:
            self._add_message(chat_id, "error", str(exc))
            yield RunFailed(str(exc), "provider_not_ready")
            return

        box = await self._tools(chat_id)
        for warning in box.warnings:
            yield Custom("sagebox.status", {"text": warning})
        # Per chat and not per run: a runtime keeps the tool handlers of the run that created its session.
        surfaces = self._surfaces.setdefault(chat_id, [])
        surfaces.clear()
        tools = [self._guarded(tool, surfaces) for tool in box.tools]

        request = RunRequest(
            chat_id=chat_id,
            prompt=self._with_context(text, router_id),
            provider=session_provider,
            tools=tools,
            system_prompt=system_prompt({tool.name for tool in tools}, instructions.system),
            history=history,
            preamble=preamble(instructions.pre),
        )
        calls: dict[str, dict[str, Any]] = {}
        async for event in self._runtime.run(request):
            event = self._explained(self._cleaned(event), provider.info.refusal_hint)
            self._persist(chat_id, event, calls)
            yield event
            while surfaces:
                surface = surfaces.pop(0)
                self._persist(chat_id, surface, calls)
                yield surface

    # Helpers ---------------------------------------------------------------------------------------------------------

    def _guarded(self, tool: AgentTool, surfaces: list[Custom]) -> AgentTool:
        """The same tool with every result masked and cut to length, whatever the tool itself did. What a tool wants to show the
        person (a view, an approval card) is collected in ``surfaces`` and never reaches the model."""

        async def handler(arguments: dict[str, Any]) -> str:
            result = await tool.handler(arguments)
            if isinstance(result, ToolOutput):
                if result.surface is not None:
                    surfaces.append(Custom(*result.surface))
                result = result.text
            return limit_text(self._redactor.text(result))

        return dataclasses.replace(tool, handler=handler)

    def _cleaned(self, event: AgentEvent) -> AgentEvent:
        """Mask secrets in model output and error text before they are stored or shown."""
        if isinstance(event, TextDelta):
            return TextDelta(event.message_id, self._redactor.text(event.text))
        if isinstance(event, TextDone):
            return TextDone(event.message_id, self._redactor.text(event.text))
        if isinstance(event, ToolFinished):
            return ToolFinished(event.call_id, event.name, event.ok, self._redactor.text(event.result))
        if isinstance(event, RunFailed):
            return RunFailed(self._redactor.text(event.message), event.code)
        return event

    @staticmethod
    def _explained(event: AgentEvent, hint: str) -> AgentEvent:
        """A refused key or token gets the provider's advice on what to check."""
        if isinstance(event, RunFailed) and event.code == "authorization" and hint:
            return RunFailed(f"{event.message.rstrip()} {hint}", event.code)
        return event

    def _with_context(self, text: str, router_id: str | None) -> str:
        title = self._router_title(router_id) if router_id else None
        if not title:
            return text
        return f'[SageBox context: the person has the router "{title}" open.]\n\n{text}'

    def _persist(self, chat_id: str, event: AgentEvent, calls: dict[str, dict[str, Any]]) -> None:
        if isinstance(event, TextDone) and event.text.strip():
            self._add_message(chat_id, "assistant", event.text.strip())
        elif isinstance(event, ToolStarted):
            calls[event.call_id] = event.arguments
        elif isinstance(event, ToolFinished):
            payload = {"call_id": event.call_id, "ok": event.ok, "arguments": calls.pop(event.call_id, {})}
            self._add_message(chat_id, "tool", event.result[:_STORED_RESULT_CHARS], tool_name=event.name, payload=payload)
        elif isinstance(event, RunFailed):
            self._add_message(chat_id, "error", event.message)
        elif isinstance(event, Custom) and event.name != "sagebox.status":
            self._add_message(chat_id, event.name, "", payload=event.value)

    def _add_message(self, chat_id: str, role: str, content: str, *, tool_name: str | None = None, payload: Any = None) -> None:
        with self._db.transaction() as conn:
            conn.execute(
                "INSERT INTO chat_messages (session_id, role, content, tool_name, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    chat_id,
                    role,
                    content,
                    tool_name,
                    None if payload is None else json.dumps(payload, default=str),
                    utcnow_precise(),
                ),
            )

    def _history(self, chat_id: str) -> list[tuple[str, str]]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT role, content FROM chat_messages WHERE session_id = ? AND role IN ('user', 'assistant') ORDER BY id",
                (chat_id,),
            ).fetchall()
        return [(row["role"], row["content"]) for row in rows]

    def _touch(self, chat_id: str, provider_id: str, model: str, *, title_from: str) -> None:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT title FROM chat_sessions WHERE id = ?", (chat_id,)).fetchone()
            title = row["title"]
            if title == "New chat":
                title = " ".join(title_from.split())[:_TITLE_CHARS] or title
            conn.execute(
                "UPDATE chat_sessions SET title = ?, provider = ?, model = ?, updated_at = ? WHERE id = ?",
                (title, provider_id, model, utcnow_precise(), chat_id),
            )

    def _summary(self, chat_id: str, current: Instructions | None = None) -> dict[str, Any]:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT s.*, EXISTS (SELECT 1 FROM chat_messages m WHERE m.session_id = s.id AND m.role IN ('user', 'assistant')) "
                "AS started FROM chat_sessions s WHERE s.id = ?",
                (chat_id,),
            ).fetchone()
        if row is None:
            raise ChatNotFound(f"There is no chat {chat_id!r}.")
        summary = dict(row)
        stored, started = summary.pop("instructions"), summary.pop("started")
        #: The chat goes on with the prompts it started with; the page says so when they are not today's.
        summary["instructions_changed"] = bool(
            stored and started and Instructions.from_json(stored) != (current or self._current())
        )
        return summary

    def _current(self) -> Instructions:
        """The owner's prompts now, masked like everything else that goes to a model."""
        now = self._instructions()
        return Instructions(tuple(map(self._redactor.text, now.system)), tuple(map(self._redactor.text, now.pre)))

    def _instructions_of(self, chat_id: str, *, started: bool) -> Instructions:
        """The prompts this chat runs with: those it started with. A chat that has not started takes today's."""
        with self._db.connect() as conn:
            stored = conn.execute("SELECT instructions FROM chat_sessions WHERE id = ?", (chat_id,)).fetchone()["instructions"]
        if stored and started:
            return Instructions.from_json(stored)
        current = self._current()
        with self._db.transaction() as conn:
            conn.execute("UPDATE chat_sessions SET instructions = ? WHERE id = ?", (current.to_json(), chat_id))
        return current
