"""Write the component catalog as JSON Schema to ``src/sagebox/genui/catalog.json``.

    uv run python scripts/gen_catalog.py          # rewrite the file
    uv run python scripts/gen_catalog.py --check  # fail when the file is out of date (CI and the unit tests use this)

The front end (``frontend/src/genui``) is tested against this file, so the Python models and the React components cannot drift.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sagebox.genui.catalog import catalog_schema

TARGET = Path(__file__).resolve().parent.parent / "src" / "sagebox" / "genui" / "catalog.json"


def render() -> str:
    return json.dumps(catalog_schema(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="exit 1 when the file is not what the models produce")
    args = parser.parse_args()
    text = render()
    if args.check:
        current = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
        if current != text:
            print(f"{TARGET.name} is out of date. Run: uv run python scripts/gen_catalog.py", file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(TARGET.parent.parent.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
