# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for SageBox: one directory with two executables.

* ``SageBox`` is the windowed app (no console on Windows, the ``.app`` on macOS).
* ``sagebox-cli`` is the same program with a console. The agent starts the mikrotik-mcp child process through it (a windowed
  executable has no standard streams to speak MCP on), and CI runs ``sagebox-cli self-test`` against the frozen build.

Build with: uv run --group packaging pyinstaller packaging/sagebox.spec --noconfirm
The web UI (frontend build), the bundled skills (scripts/sync_skills.py) and the icons (packaging/make_icons.py) must exist first.
"""

import sys
from importlib.metadata import PackageNotFoundError
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 (SPECPATH is provided by PyInstaller)
ICON_DIR = ROOT / "packaging" / "icons"
ICON = ICON_DIR / ("sagebox.ico" if sys.platform == "win32" else "sagebox.icns" if sys.platform == "darwin" else "sagebox.png")

if not (ROOT / "src" / "sagebox" / "web" / "index.html").is_file():
    raise SystemExit("The web UI is not built. Run: cd frontend && npm ci && npm run build")
if not (ROOT / "src" / "sagebox" / "knowledge" / "skills").is_dir():
    raise SystemExit("The skills are not bundled yet. Run: uv run python scripts/sync_skills.py")
if not ICON.is_file():
    raise SystemExit("The icons are missing. Run: uv run --extra desktop --group packaging python packaging/make_icons.py")

# Data files that live next to the code: the web UI, migrations, prompts, skills, the catalog, the command database.
datas = collect_data_files("sagebox") + collect_data_files("routeros_lsp") + collect_data_files("copilot")
datas += collect_data_files("mcp_mikrotik")

# Packages that ask importlib.metadata for their own version or find plugins through entry points.
for distribution in ("sagebox", "mcp", "mcp-server-mikrotik", "github-copilot-sdk", "keyring", "routeros-lsp", "a2ui-core", "ag-ui-protocol"):
    try:
        datas += copy_metadata(distribution)
    except PackageNotFoundError:
        pass

hiddenimports = []
# Imported inside functions or by name: the Qt shell, the child process, the self-test, the tools and the mikrotik-mcp tool modules.
for package in ("sagebox", "mcp_mikrotik", "uvicorn", "websockets", "keyring.backends", "copilot"):
    hiddenimports += collect_submodules(package)

analysis = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "mypy", "ruff", "pre_commit"],
    noarchive=False,
)


def wanted(entry):
    """Leave out what the app never loads: the QML modules, debug builds of the Chromium resources and the other locales of the
    web engine (the UI is in English). About 150 MB. ``sagebox-cli self-test`` renders the UI from the frozen build to prove it."""
    dest = "/" + entry[0].replace("\\", "/")
    if dest.startswith("/PySide6/qml/"):
        return False
    if dest.endswith((".debug.pak", ".debug.bin")):
        return False
    return not ("/translations/qtwebengine_locales/" in dest and not dest.endswith("/en-US.pak"))


analysis.binaries = [entry for entry in analysis.binaries if wanted(entry)]
analysis.datas = [entry for entry in analysis.datas if wanted(entry)]
archive = PYZ(analysis.pure)  # noqa: F821

common = dict(exclude_binaries=True, icon=str(ICON), upx=False, strip=False)
gui = EXE(archive, analysis.scripts, [], name="SageBox", console=False, **common)  # noqa: F821
cli = EXE(archive, analysis.scripts, [], name="sagebox-cli", console=True, **common)  # noqa: F821
collected = COLLECT(gui, cli, analysis.binaries, analysis.datas, upx=False, strip=False, name="SageBox")  # noqa: F821

if sys.platform == "darwin":
    BUNDLE(  # noqa: F821
        collected,
        name="SageBox.app",
        icon=str(ICON),
        bundle_identifier="org.wiresage.sagebox",
        info_plist={
            "CFBundleName": "SageBox",
            "CFBundleDisplayName": "SageBox",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
