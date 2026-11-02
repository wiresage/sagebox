"""What happens during an agent run, and how it looks on the wire.

The runtime yields the small dataclasses below, so nothing else depends on a wire format. ``WireEncoder`` turns them into AG-UI
events (https://docs.ag-ui.com), camelCase JSON, which is what the chat WebSocket sends to the browser. AG-UI is used for its event
names and ordering only; the transport is SageBox's own.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from sagebox.agent.tools.base import as_json


@dataclass(frozen=True)
class TextDelta:
    message_id: str
    text: str


@dataclass(frozen=True)
class TextDone:
    message_id: str
    text: str


@dataclass(frozen=True)
class ToolStarted:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolFinished:
    call_id: str
    name: str
    ok: bool
    result: str


@dataclass(frozen=True)
class RunFailed:
    message: str
    code: str | None = None


@dataclass(frozen=True)
class Custom:
    """A SageBox event outside the AG-UI core: ``sagebox.status``, ``sagebox.ui``, ``sagebox.change``."""

    name: str
    value: Any


AgentEvent = TextDelta | TextDone | ToolStarted | ToolFinished | RunFailed | Custom


class WireEncoder:
    """Encodes the events of one run. AG-UI wants a start before the content of a message; this keeps track of that."""

    def __init__(self, thread_id: str, run_id: str | None = None) -> None:
        self.thread_id = thread_id
        self.run_id = run_id or uuid.uuid4().hex
        self._open: set[str] = set()
        self._streamed: set[str] = set()
        self.failed = False

    def started(self) -> list[BaseEvent]:
        return [RunStartedEvent(thread_id=self.thread_id, run_id=self.run_id, timestamp=_now())]

    def finished(self) -> list[BaseEvent]:
        out = self._close_all()
        if not self.failed:
            out.append(RunFinishedEvent(thread_id=self.thread_id, run_id=self.run_id, timestamp=_now()))
        return out

    def encode(self, event: AgentEvent) -> list[BaseEvent]:
        if isinstance(event, TextDelta):
            self._streamed.add(event.message_id)
            return [*self._open_message(event.message_id), TextMessageContentEvent(message_id=event.message_id, delta=event.text)]
        if isinstance(event, TextDone):
            out = self._open_message(event.message_id)
            if event.text and event.message_id not in self._streamed:
                out.append(TextMessageContentEvent(message_id=event.message_id, delta=event.text))
            return out + self._close(event.message_id)
        if isinstance(event, ToolStarted):
            return [
                ToolCallStartEvent(tool_call_id=event.call_id, tool_call_name=event.name),
                ToolCallArgsEvent(tool_call_id=event.call_id, delta=as_json(event.arguments)),
                ToolCallEndEvent(tool_call_id=event.call_id),
            ]
        if isinstance(event, ToolFinished):
            return [
                ToolCallResultEvent(
                    message_id=f"{event.call_id}-result", tool_call_id=event.call_id, content=event.result, role="tool"
                )
            ]
        if isinstance(event, RunFailed):
            self.failed = True
            return [*self._close_all(), RunErrorEvent(message=event.message, code=event.code, timestamp=_now())]
        return [CustomEvent(name=event.name, value=event.value)]

    def _open_message(self, message_id: str) -> list[BaseEvent]:
        if message_id in self._open:
            return []
        self._open.add(message_id)
        return [TextMessageStartEvent(message_id=message_id, role="assistant")]

    def _close(self, message_id: str) -> list[BaseEvent]:
        if message_id not in self._open:
            return []
        self._open.discard(message_id)
        return [TextMessageEndEvent(message_id=message_id)]

    def _close_all(self) -> list[BaseEvent]:
        return [e for message_id in sorted(self._open) for e in self._close(message_id)]


def dump(event: BaseEvent) -> str:
    """One event as the JSON text frame the browser receives."""
    return event.model_dump_json(by_alias=True, exclude_none=True)


def _now() -> int:
    return int(time.time() * 1000)
