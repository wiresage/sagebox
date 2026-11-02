"""The system prompt: a base text and the sections that depend on which tools exist."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

_DIR = Path(__file__).parent / "prompts"

#: Replaces the runtime's own identity and tone sections, which say it is GitHub Copilot working on code.
IDENTITY = "You are the SageBox assistant, built into a desktop manager for MikroTik RouterOS."
TONE = "Be brief and plain. Say what you found and what to do next. No flattery, no filler."


def _read(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8").strip()


def system_prompt(tool_names: Collection[str]) -> str:
    """The prompt for a session that has these tools. A section appears only when its tool does, so the model is never
    told to call something it cannot."""
    parts = [_read("system.md"), _read("changes.md" if "propose_change" in tool_names else "no_changes.md")]
    if "render_ui" in tool_names:
        parts.append(_read("views.md"))
    return "\n\n".join(parts)
