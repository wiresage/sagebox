# ADR 0005: Packaging and release

- Status: proposed for the PoC (2026-11-02), awaiting the maintainer's OK
- Related: [ADR 0001](0001-ui-stack.md), [architecture, section 12](../architecture.md#12-packaging-ci-and-release)

## Context

The PoC needs proper installers for Windows, macOS and Linux, built by CI. A version tag must publish them to this repository's GitHub Releases. The repository is private, so nothing goes to PyPI or any other public registry. Code signing and notarization stay documented TODOs. The developer machine runs Windows 11 only. The organization is on the GitHub Free plan (2,000 private-repository minutes a month; Windows counts twice, macOS ten times).

## Decision

1. **Freezer:** PyInstaller 6.22 in one-directory mode, built from the `desktop` extra. Hooks handle QtWebEngine. The built web UI and the bundled skills are data files. The mikrotik-mcp child is started through a hidden subcommand of the same executable, because a frozen app has no separate `python`.
2. **Installers**, one native wrapper per system, all driven by scripts under `packaging/`:
   - Windows: an Inno Setup installer (`.exe`), per-user by default, with Start menu entry and uninstaller.
   - macOS: a `.app` inside a `.dmg` (arm64, built on `macos-latest`).
   - Linux: a `.deb` (`dpkg-deb`) and an AppImage, built on `ubuntu-22.04`. The PySide6 6.12 wheels need glibc 2.34, so the builds support Ubuntu 22.04, Debian 12 and newer.
3. **Release:** `release.yml` runs on tags `v*`. It builds on all three systems, writes `SHA256SUMS` and creates the GitHub Release with `gh release create`, marked as a pre-release when the tag has a suffix (`v0.1.0-alpha.1`). No PyPI, no registry, no container image.
4. **Versions:** Conventional Commits and GitVersion decide the next version, as in mikrotik-mcp and routeros-lsp. `pyproject.toml` keeps the placeholder `0.0.0` and CI writes the real value (converted to PEP 440 for the wheel). The tag is the single source for installer names: `SageBox-<version>-windows-x64-setup.exe`, `SageBox-<version>-macos-arm64.dmg`, `sagebox_<version>_amd64.deb`, `SageBox-<version>-linux-x86_64.AppImage`.
5. **CI cost control:** tests run on all three systems for every push and pull request. Installer builds run for tags, manual dispatch and changes under `packaging/`.
6. **Signing (TODO, documented in `docs/packaging.md`):** Windows Authenticode (or Azure Trusted Signing), macOS Developer ID plus `notarytool`, a GPG key for the `.deb`. Until then Windows SmartScreen and macOS Gatekeeper warn on first launch, and the docs say how to proceed.

## Alternatives considered

| Option | Why not (for the PoC) |
|---|---|
| Briefcase 0.4.7 | One configuration for MSI, DMG, `.deb`, `.rpm` and AppImage, which is attractive. But its Linux system packages use the distribution's Python (3.11 or newer required), and its AppImage backend is documented as best effort and incompatible with some binary wheels; PySide6 and WebEngine are not covered in its documentation. Too many unknowns to discover in CI. Revisit if the `packaging/` scripts grow heavy |
| Nuitka (`pyside6-deploy`) | Slow builds, and the compiler is AGPL. No gain for a PoC |
| `flet build` | Needs the Flutter toolchain and produces no installers |
| Tauri or Electron with a Python sidecar | Brings Rust or Node into the shell, against the brief |
| MSI with WiX on Windows | More setup than Inno Setup for the same result. Possible later if an enterprise needs MSI |

## Consequences

- Installers are 150 to 250 MB because of QtWebEngine ([ADR 0001](0001-ui-stack.md)).
- The first agent chat downloads the Copilot runtime (153 MB on Windows, [ADR 0002](0002-agent-runtime.md)) unless `COPILOT_CLI_PATH` points at a copy. The installer does not bundle it.
- macOS and Linux installers are verified by CI only, plus a local container rehearsal for Linux. The Windows installer is verified by downloading the CI artifact and installing it silently.
- A full three-system installer run costs roughly 200 billed minutes on the Free plan, so about ten a month at most. Going public or buying minutes lifts that.
- Unsigned builds show warnings (SmartScreen, Gatekeeper). That is accepted for a private PoC.

## Revisit when

The repository becomes public (free minutes, signing worth doing), installers must be smaller, or an enterprise asks for MSI or a signed `.deb` repository.
