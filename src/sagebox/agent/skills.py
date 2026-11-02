"""The bundled RouterOS knowledge: the routeros-skills tree under ``sagebox/knowledge/skills``.

The tree is generated at build time by ``scripts/sync_skills.py`` from a pinned commit of wiresage/routeros-skills and is not
committed. The Copilot runtime reads each ``SKILL.md`` itself; the agent opens the long reference pages through
``read_skill_file``, which can only reach files inside a skill's own folder.
"""

from __future__ import annotations

from pathlib import Path

#: Text formats the agent may open. Nothing else in a skill folder is served.
READABLE = frozenset({".md", ".txt", ".rsc", ".py", ".sh", ".ps1", ".json", ".yaml", ".yml"})
MAX_CHARS = 40_000


def skills_dir() -> Path | None:
    """The folder with the skills, or None when this build has none (a source tree before ``sync_skills.py`` ran)."""
    path = Path(__file__).resolve().parent.parent / "knowledge" / "skills"
    return path if path.is_dir() else None


def list_skills(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir() if (p / "SKILL.md").is_file())


def read_skill_file(root: Path, skill: str, relative: str, offset: int = 0) -> str:
    """The text of a file inside one skill, in pages of ``MAX_CHARS`` characters. Raises ``ValueError`` for anything else."""
    root = root.resolve()
    skill_dir = (root / skill).resolve()
    if skill_dir.parent != root or not (skill_dir / "SKILL.md").is_file():
        raise ValueError(f"Unknown skill {skill!r}. Known skills: {', '.join(list_skills(root))}.")
    target = (skill_dir / relative).resolve()
    if not target.is_relative_to(skill_dir):
        raise ValueError("The path must stay inside the skill folder.")
    if not target.is_file():
        raise ValueError(
            f"{relative!r} is not a file in the skill {skill!r}. Open the INDEX.md of its references folder to see what exists."
        )
    if target.suffix.lower() not in READABLE:
        raise ValueError(f"Only text files can be read, not {target.suffix or 'files without an extension'}.")
    text = target.read_text(encoding="utf-8", errors="replace")
    offset = max(offset, 0)
    page = text[offset : offset + MAX_CHARS]
    if offset + MAX_CHARS < len(text):
        page += f"\n\n[Page ends at character {offset + MAX_CHARS} of {len(text)}. Call again with offset={offset + MAX_CHARS} to continue.]"
    return page
