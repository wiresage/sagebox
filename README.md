# SageBox

An AI-native desktop manager for MikroTik RouterOS, from the [WireSage](https://github.com/wiresage) organization. A proof of concept for what WinBox could be with an assistant built in.

SageBox does what WinBox does for everyday work (connect to a router, look at it, change it) and adds four things WinBox does not have:

- **An assistant that knows RouterOS.** It reads your routers with read-only tools, uses the RouterOS knowledge bundled with the app, checks every script with [routeros-lsp](https://github.com/wiresage/routeros-lsp) and explains what it finds.
- **Views the assistant builds on demand**, from a catalog of components the app owns: a live traffic chart, a table, a form. No model-generated code is ever run.
- **Many routers in one window**, with a global search over views, commands and live rows.
- **A change workflow.** Nothing reaches a router without the exact commands on screen, a script check, your explicit approval, RouterOS Safe Mode and a history entry.

**Status: proof of concept.** It runs on Windows, macOS and Linux, with installers built by CI. See [what works and what does not](#what-works-today) before you use it on a router you care about.

| | |
|---|---|
| ![Live charts the assistant generated](docs/images/live-charts.jpg) | ![A generated form](docs/images/generated-form.jpg) |
| ![The approval card](docs/images/approval-card.jpg) | ![A change held by Safe Mode](docs/images/safe-mode-held.jpg) |

*Screenshots of the demo mode, which uses fake routers and a scripted assistant.*

## What works today

- Add routers, with the password in the OS keychain and the SSH host key pinned after you confirm its fingerprint. Find them on the network with MNDP discovery.
- A dashboard (identity, version, CPU, memory, uptime), tables for interfaces, IP addresses, routes, firewall rules, DHCP leases and logs, a menu browser for any RouterOS menu, a terminal and `Ctrl+K` search.
- The assistant (`Ctrl+J`): pick GitHub Copilot, OpenAI, Anthropic, your Claude plan (through the Claude Code installed on the computer, no API key) or an OpenAI-compatible server (Ollama and the like), and chat about the connected router. It has the router tools of [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp), the 34 skills of [routeros-skills](https://github.com/wiresage/routeros-skills) and the script check.
- Generated views: a live traffic chart, forms, and live tables the assistant can open in a modal and make editable (add, change, disable, remove). Every edit is only a proposal.
- Changes: proposed by the assistant or a form, checked, approved by you on a card that shows the exact commands, applied inside Safe Mode and held until you keep or revert them (or a timer reverts them), with a history.

What does not work, or was not tested: signing and auto-update, MAC-layer connections and RoMON, and everything that needs a key or a token nobody had: the Copilot sign-in, OpenAI and Anthropic keys and a real model writing views were only tested against mock servers and scripted runs. [docs/security.md](docs/security.md) lists the gaps, and [PROGRESS.md](PROGRESS.md) the rest.

## Install

Installers for Windows (`.exe`), macOS (`.dmg`, Apple silicon) and Linux (`.deb` and AppImage) are on the [Releases](https://github.com/wiresage/sagebox/releases) page of this private repository. They are not signed, so Windows SmartScreen and macOS Gatekeeper warn on the first start; [docs/packaging.md](docs/packaging.md) says how to proceed. The first chat downloads the Copilot runtime (about 150 MB).

## Try it from source

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and Node 22 or newer.

```bash
uv sync --frozen --extra desktop
(cd frontend && npm ci && npm run build)
uv run python scripts/sync_skills.py
uv run sagebox --demo          # the window, with two fake routers and a scripted assistant
```

In the demo, ask the assistant for "a chart of the traffic", "a form to add a VLAN" or "a VLAN". More in [docs/development.md](docs/development.md).

## How it fits together

A Python core (FastAPI on `127.0.0.1`, SQLite, the OS keychain) serves a React app, shown in a PySide6 window. Routers are reached over SSH, which gives structured reads and RouterOS Safe Mode. The assistant runs on the GitHub Copilot SDK, with its bring-your-own-key mode for the other providers. Generated views are [A2UI](https://a2ui.org) messages drawn by a catalog SageBox owns. The reasons are in [docs/architecture.md](docs/architecture.md) and the five records in [docs/adr/](docs/adr/).

## Documents

- [docs/architecture.md](docs/architecture.md): what it is made of and why
- [docs/adr/](docs/adr/): decisions on the UI stack, the agent runtime, the generative UI protocol, the RouterOS transport and packaging
- [docs/provider-auth.md](docs/provider-auth.md): how each AI provider may be signed in to, and what the terms say
- [docs/security.md](docs/security.md): what is protected, how, and what is not
- [docs/development.md](docs/development.md), [docs/packaging.md](docs/packaging.md), [docs/releasing.md](docs/releasing.md)
- [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md): conventions for agents and people
- [docs/roadmap.md](docs/roadmap.md): the phases after the proof of concept, what each needs and when it is done
- [screenshots/](screenshots/): the screens as they look today, for design work
- [PROGRESS.md](PROGRESS.md): build log, what is done, what is open

## Companion projects

- [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp): the agent's router tools
- [routeros-skills](https://github.com/wiresage/routeros-skills): the agent's RouterOS knowledge
- [routeros-lsp](https://github.com/wiresage/routeros-lsp): checks every RouterOS script before it is shown or applied

## License

[MIT](LICENSE). The bundled RouterOS reference pages are MikroTik's documentation and keep their own copyright (see the notice that the installers carry).

MikroTik, RouterOS and WinBox are trademarks of MikroTik. This project is not affiliated with or endorsed by MikroTik.
