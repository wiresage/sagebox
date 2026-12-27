"""Fetch the routeros-skills knowledge the agent reads: the newest commit, unless one is named.

    uv run python scripts/sync_skills.py                  # the newest knowledge; keeps what is there when GitHub is unreachable
    uv run python scripts/sync_skills.py --commit <sha>   # one exact commit, to reproduce a build
    uv run python scripts/sync_skills.py --force          # download again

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


def latest(token: str | None) -> tuple[str, str]:
    """The sha and the date of the newest commit of the default branch."""
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        response = client.get(f"https://api.github.com/repos/{REPOSITORY}/commits/HEAD", headers=headers)
    response.raise_for_status()
    body = response.json()
    return str(body["sha"]), str(body["commit"]["committer"]["date"])[:10]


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
    parser.add_argument("--commit", help="a commit of routeros-skills (default: the newest)")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    present = MARKER.read_text(encoding="utf-8").split() if MARKER.is_file() else []
    commit, date = args.commit, ""
    if not commit:
        try:
            commit, date = latest(token)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            if present:
                print(f"sync_skills: could not ask for the newest commit ({exc}); keeping {present[0][:7]}", file=sys.stderr)
                return 0
            print(f"sync_skills: could not ask for the newest commit: {exc}", file=sys.stderr)
            return 1
    if not args.force and present and present[0] == commit:
        print(f"routeros-skills {commit[:7]} is already in {TARGET.relative_to(ROOT)}")
        return 0
    print(f"Downloading {REPOSITORY} at {commit[:7]} ...")
    try:
        archive = download(commit, token)
    except httpx.HTTPError as exc:
        print(f"sync_skills: download failed: {exc}", file=sys.stderr)
        return 1
    count = extract(archive, TARGET)
    if count == 0:
        print("sync_skills: the archive held no skills", file=sys.stderr)
        return 1
    MARKER.write_text(f"{commit} {date}".strip() + "\n", encoding="utf-8", newline="\n")
    print(f"Installed {count} skills into {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
