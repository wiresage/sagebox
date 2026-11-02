"""A tool the agent can call, independent of the agent runtime.

Handlers are async and return text for the model. They never raise for a problem the model can fix (a bad menu, an unknown
router): they return an ``Error: ...`` text instead, so the model corrects itself in the same turn.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

#: What one tool result may hold. Longer output is cut with a note; it would only burn the model's context.
MAX_RESULT_CHARS = 30_000


@dataclass(frozen=True)
class AgentTool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], Awaitable[str]]
    #: "auto" lets the runtime load the tool on demand (good for the many router tools); "never" keeps it always loaded.
    defer: Literal["auto", "never"] = "never"
    read_only: bool = True


def limit_text(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return (
        text[:limit]
        + f"\n\n[Output cut at {limit} of {len(text)} characters. Ask for less, for example with a filter or a limit.]"
    )


def as_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, indent=None, separators=(",", ":"))


def error(message: str) -> str:
    return f"Error: {message}"


def schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}
