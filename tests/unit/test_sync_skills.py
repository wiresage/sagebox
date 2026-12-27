"""The script that fetches the bundled knowledge: it must keep every file inside the target folder."""

from __future__ import annotations

import importlib.util
import io
import sys
import tarfile
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync_skills.py"


@pytest.fixture(scope="module")
def sync() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sync_skills", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["sync_skills"] = module
    spec.loader.exec_module(module)
    return module


def archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def test_the_skills_notice_and_license_are_extracted_and_nothing_else(sync: ModuleType, tmp_path: Path) -> None:
    data = archive(
        {
            "routeros-skills-abc/skills/routeros-dns/SKILL.md": b"# DNS",
            "routeros-skills-abc/skills/routeros-dns/references/INDEX.md": b"index",
            "routeros-skills-abc/skills/routeros-bgp/SKILL.md": b"# BGP",
            "routeros-skills-abc/NOTICE.md": b"notice",
            "routeros-skills-abc/LICENSE": b"mit",
            "routeros-skills-abc/tools/crawl.py": b"print()",
            "routeros-skills-abc/README.md": b"readme",
        }
    )
    assert sync.extract(data, tmp_path) == 2
    found = sorted(str(p.relative_to(tmp_path)).replace("\\", "/") for p in tmp_path.rglob("*") if p.is_file())
    assert found == [
        "routeros-skills-LICENSE",
        "routeros-skills-NOTICE.md",
        "skills/routeros-bgp/SKILL.md",
        "skills/routeros-dns/SKILL.md",
        "skills/routeros-dns/references/INDEX.md",
    ]


@pytest.mark.parametrize(
    "name",
    ["top/skills/../../escape.md", "top/skills/x/../../../escape.md", "/abs/skills/x/SKILL.md", "top/skills/C:/x/SKILL.md"],
)
def test_members_that_could_leave_the_folder_are_skipped(sync: ModuleType, tmp_path: Path, name: str) -> None:
    target = tmp_path / "target"
    sync.extract(archive({name: b"x", "top/skills/ok/SKILL.md": b"ok"}), target)
    assert not (tmp_path / "escape.md").exists()
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == ["SKILL.md"]


def test_an_old_tree_is_replaced_not_merged(sync: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "skills" / "gone").mkdir(parents=True)
    (tmp_path / "skills" / "gone" / "SKILL.md").write_text("old", encoding="utf-8")
    sync.extract(archive({"top/skills/new/SKILL.md": b"new"}), tmp_path)
    assert [p.name for p in (tmp_path / "skills").iterdir()] == ["new"]


def test_the_newest_commit_is_taken_and_kept_when_github_is_unreachable(
    sync: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sync, "TARGET", tmp_path)
    monkeypatch.setattr(sync, "ROOT", tmp_path)
    monkeypatch.setattr(sync, "MARKER", tmp_path / "skills" / ".commit")
    monkeypatch.setattr(sys, "argv", ["sync_skills"])
    monkeypatch.setattr(sync, "latest", lambda token: ("a" * 40, "2026-12-27"))
    monkeypatch.setattr(sync, "download", lambda commit, token: archive({"top/skills/x/SKILL.md": b"x"}))
    assert sync.main() == 0
    assert (tmp_path / "skills" / ".commit").read_text(encoding="utf-8").split() == ["a" * 40, "2026-12-27"]

    def offline(token: str | None) -> tuple[str, str]:
        raise sync.httpx.ConnectError("offline")

    monkeypatch.setattr(sync, "latest", offline)
    assert sync.main() == 0
    assert (tmp_path / "skills" / "x" / "SKILL.md").is_file()
