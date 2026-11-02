"""Fetch the routeros-skills knowledge the agent reads, at the commit this repository pins.

    uv run python scripts/sync_skills.py          # download if the pinned commit is not already in place
    uv run python scripts/sync_skills.py --force  # download again

The skills land in ``src/sagebox/knowledge/skills`` (not committed). The installers include that folder, and the agent reads it at run
time. MikroTik's documentation inside the references keeps its own copyright; the NOTICE of routeros-skills is copied next to it.
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import sys
import tarfile
from pathlib import Path, PurePosixPath

import httpx

#: Bump this to take newer knowledge, then run the script and commit the change.
ROUTEROS_SKILLS_COMMIT = "9cd652618074b1dabcc508a9fb6c53683b0ce526"
REPOSITORY = "wiresage/routeros-skills"

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src" / "sagebox" / "knowledge"
MARKER = TARGET / "skills" / ".commit"


def download(commit: str, token: str | None) -> bytes:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = f"https://codeload.github.com/{REPOSITORY}/tar.gz/{commit}"
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        response = client.get(url, headers=headers)
    response.raise_for_status()
    return response.content


def safe_parts(name: str) -> tuple[str, ...] | None:
    """The path of an archive member without its top folder, or None when it could point outside the target.

    A part with a colon or a backslash is refused too: on Windows ``Path("x").joinpath("C:", "y")`` leaves the folder.
    """
    path = PurePosixPath(name)
    parts = path.parts[1:]
    if path.is_absolute() or not parts or any(part in ("..", ".", "") or ":" in part or "\\" in part for part in parts):
        return None
    return parts


def extract(archive: bytes, target: Path) -> int:
    """Copy ``skills/`` and the NOTICE and LICENSE of the repository. Returns the number of skills."""
    count = 0
    skills = target / "skills"
    if skills.exists():
        shutil.rmtree(skills)
    skills.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            parts = safe_parts(member.name)
            if parts is None or not (member.isfile() or member.isdir()):
                continue
            if parts[0] == "skills" and len(parts) > 1:
                destination = skills.joinpath(*parts[1:])
            elif parts in (("NOTICE.md",), ("LICENSE",)):
                destination = target / f"routeros-skills-{parts[0]}"
            else:
                continue
            if not destination.resolve().is_relative_to(target.resolve()):
                continue
            if member.isdir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            if source is not None:
                destination.write_bytes(source.read())
            if len(parts) == 3 and parts[2] == "SKILL.md":
                count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="download again even if the pinned commit is in place")
    parser.add_argument("--commit", default=ROUTEROS_SKILLS_COMMIT, help="a commit of routeros-skills (default: the pinned one)")
    args = parser.parse_args()

    if not args.force and MARKER.is_file() and MARKER.read_text(encoding="utf-8").strip() == args.commit:
        print(f"routeros-skills {args.commit[:7]} is already in {TARGET.relative_to(ROOT)}")
        return 0
    print(f"Downloading {REPOSITORY} at {args.commit[:7]} ...")
    try:
        archive = download(args.commit, os.environ.get("GITHUB_TOKEN"))
    except httpx.HTTPError as exc:
        print(f"sync_skills: download failed: {exc}", file=sys.stderr)
        return 1
    count = extract(archive, TARGET)
    if count == 0:
        print("sync_skills: the archive held no skills", file=sys.stderr)
        return 1
    MARKER.write_text(args.commit + "\n", encoding="utf-8", newline="\n")
    print(f"Installed {count} skills into {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
