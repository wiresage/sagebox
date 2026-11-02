#!/usr/bin/env python3
"""Fail when a Markdown file contains an em dash or an en dash.

The WireSage repositories write plain sentences without them (see AGENTS.md). Run it with no arguments to check every tracked
Markdown file, or pass paths. Standard library only.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DASHES = {chr(0x2014): "em dash", chr(0x2013): "en dash"}


def tracked_markdown() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "*.md"], capture_output=True, text=True, check=True).stdout
    return [Path(line) for line in out.splitlines() if line]


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or tracked_markdown()
    bad = 0
    for path in paths:
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for char, name in DASHES.items():
                if char in line:
                    print(f"{path}:{number}: {name}: {line.strip()[:100]}")
                    bad += 1
    if bad:
        print(f"{bad} line(s) with a dash. Use a comma, a colon, parentheses or a new sentence.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
