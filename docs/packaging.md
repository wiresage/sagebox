# Packaging

How SageBox is turned into installers, what is in them and what is still missing. The decisions are in [ADR 0005](adr/0005-packaging-and-release.md); how a release is cut is in [releasing.md](releasing.md).

## What is built

| System | File | Made with | Built on |
|---|---|---|---|
| Windows | `SageBox-<version>-windows-x64-setup.exe` | PyInstaller and Inno Setup | `windows-latest` |
| macOS | `SageBox-<version>-macos-arm64.dmg` | PyInstaller and `hdiutil` | `macos-latest` (Apple silicon) |
| Linux | `sagebox_<version>_amd64.deb` and `SageBox-<version>-linux-x86_64.AppImage` | PyInstaller, `dpkg-deb` and `appimagetool` | `ubuntu-22.04` |

Each installer holds the same program: a one-directory PyInstaller bundle with two executables.

- `SageBox` is the windowed app (no console on Windows, the `.app` on macOS).
- `sagebox-cli` is the same program with a console. The assistant starts the router tool process of mikrotik-mcp through it (a windowed executable has no standard streams to speak MCP on), and CI runs `sagebox-cli self-test` against every frozen build.

The bundle holds the Python runtime, the Qt web engine, the built web UI, the RouterOS knowledge (the skills of [routeros-skills](https://github.com/wiresage/routeros-skills) at the commit pinned in `scripts/sync_skills.py`), the RouterOS command database of routeros-lsp and the database migrations. It is about 500 MB unpacked and 150 to 250 MB as an installer, almost all of it Qt. The spec leaves out the QML modules, the debug builds of the Chromium resources and the web engine's other locales (about 150 MB), because the app never loads them; `sagebox-cli self-test` renders the UI from the frozen build to prove that nothing needed went with them.

The bundle does not contain the Copilot runtime. The first chat downloads it (about 150 MB, from GitHub) into the user's data folder. To install offline, put a copy where `COPILOT_CLI_PATH` points.

## Build on this machine

You need the dependencies of the `desktop` extra and the `packaging` group, the built web UI and the skills:

```bash
uv sync --frozen --extra desktop --group packaging
(cd frontend && npm ci && npm run build)
uv run python scripts/sync_skills.py
uv run --extra desktop --group packaging python packaging/make_icons.py   # renders src/sagebox/desktop/icon.svg into packaging/icons
uv run pyinstaller packaging/sagebox.spec --noconfirm --distpath dist --workpath build/pyi
dist/SageBox/sagebox-cli self-test             # Windows: dist\SageBox\sagebox-cli.exe self-test
```

On Linux add `--no-sandbox` to the self-test when you run as root or in a container. Then, per system:

```bash
iscc /DAppVersion=0.1.0-alpha.1 packaging/windows/sagebox.iss     # Windows, needs Inno Setup
sh packaging/macos/build_dmg.sh 0.1.0-alpha.1                       # macOS
sh packaging/linux/build_deb.sh 0.1.0-alpha.1                       # Linux
sh packaging/linux/build_appimage.sh 0.1.0-alpha.1 /path/to/appimagetool-x86_64.AppImage
```

`packaging/linux/rehearse.sh` does the whole Linux build in an Ubuntu 22.04 container, installs the `.deb` with `apt` and runs the self-test of the installed copy:

```bash
docker run --rm -v "$PWD:/src:ro" ubuntu:22.04 sh /src/packaging/linux/rehearse.sh
```

## What the installers do

- **Windows.** Installs for the current user by default (no administrator rights, `%LOCALAPPDATA%\Programs\SageBox`), with a Start menu entry, an optional desktop shortcut and an uninstaller. The standard dialog offers an install for all users.
- **macOS.** A disk image with `SageBox.app` and a link to `/Applications`. Drag the app onto the link.
- **Linux, `.deb`.** Installs to `/opt/sagebox`, adds `/usr/bin/sagebox`, a menu entry and an icon. It supports Ubuntu 22.04, Debian 12 and newer (the PySide6 wheels need glibc 2.34).
- **Linux, AppImage.** One file. `chmod +x` it and run it.

Uninstalling removes the program and keeps the data: the database, the logs and the Copilot runtime are in the user's data folder (`%LOCALAPPDATA%\WireSage\SageBox` on Windows, `~/Library/Application Support/SageBox` on macOS, `~/.local/share/SageBox` on Linux), and the router passwords and API keys are in the OS keychain under the service name `sagebox`. Delete them by hand to remove everything.

## First start, because the builds are not signed

- **Windows.** SmartScreen says the app is unrecognized. Choose "More info", then "Run anyway".
- **macOS.** Gatekeeper refuses an app from an unidentified developer. Control-click the app, choose Open, and confirm. Or remove the quarantine flag: `xattr -dr com.apple.quarantine /Applications/SageBox.app`.
- **Linux.** Ubuntu 24.04 restricts the user namespaces that Chromium's sandbox needs, and the web view cannot start without them. The `sagebox` launcher detects this and switches the sandbox off for SageBox's own local page. Set `SAGEBOX_KEEP_SANDBOX=1` to refuse that.

## Signing (not done)

Nothing is signed. Adding it is a change to `.github/workflows/release.yml` and a few repository secrets:

- **Windows:** Authenticode with a code signing certificate, or Azure Trusted Signing. Sign `SageBox.exe`, `sagebox-cli.exe` and the setup file (`signtool`, in the Inno Setup `SignTool` option).
- **macOS:** a Developer ID Application certificate, `codesign --options runtime --deep` on the app, then `xcrun notarytool submit --wait` and `xcrun stapler staple` on the dmg. PyInstaller can sign during the build with `codesign_identity` and `entitlements_file` in the spec.
- **Linux:** a GPG signature for the `.deb`, and an apt repository if it should update by itself.

## Not done

No auto-update, no MSI, no `.rpm`, no Linux arm64 and no macOS Intel build.
