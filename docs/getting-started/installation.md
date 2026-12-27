# Installation

## Installers

Installers for Windows (`.exe`), macOS (`.dmg`, Apple silicon) and Linux (`.deb` and AppImage) are on the [Releases](https://github.com/wiresage/sagebox/releases) page of this private repository. They are not signed, so Windows SmartScreen and macOS Gatekeeper warn on the first start; [packaging.md](../packaging.md) says how to proceed. The first chat with the Copilot provider downloads the Copilot runtime (about 150 MB).

## From source

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and Node 22 or newer.

```bash
uv sync --frozen --extra desktop
(cd frontend && npm ci && npm run build)
uv run python scripts/sync_skills.py
uv run sagebox --demo          # the window, with two fake routers and a scripted assistant
```

In the demo, ask the assistant for "a chart of the traffic", "a form to add a VLAN" or "a VLAN". Without `--demo` the app saves your routers in the user data folder and their passwords in the OS keychain.

More in [development.md](development.md).
