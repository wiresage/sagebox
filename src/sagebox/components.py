"""The WireSage parts SageBox ships with, and which version of each is in this build. Nothing here is typed in by hand."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from routeros_lsp.analyze import bundled_schema

from sagebox.agent.skills import list_skills, skills_dir


def _package(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def components() -> list[dict[str, str | None]]:
    root = skills_dir()
    commit = date = None
    count = 0
    if root is not None:
        count = len(list_skills(root))
        if (root / ".commit").is_file():
            words = (root / ".commit").read_text(encoding="utf-8").split()
            commit = words[0][:7] if words else None
            date = words[1] if len(words) > 1 else None
    schema = bundled_schema()
    return [
        {
            "name": "mikrotik-mcp",
            "version": _package("mcp-server-mikrotik"),
            "detail": "The router tools the assistant reads with.",
            "url": "https://github.com/wiresage/mikrotik-mcp",
        },
        {
            "name": "routeros-skills",
            "version": commit,
            "detail": f"{count} skills of RouterOS knowledge" + (f", as of {date}." if date else ".")
            if root is not None
            else "Not bundled in this build.",
            "url": "https://github.com/wiresage/routeros-skills",
        },
        {
            "name": "routeros-lsp",
            "version": _package("routeros-lsp"),
            "detail": "Checks every script before it is shown or applied"
            + (f", with the commands of RouterOS {schema.version}." if schema is not None else "."),
            "url": "https://github.com/wiresage/routeros-lsp",
        },
    ]
