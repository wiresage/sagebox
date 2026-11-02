# SageBox

An AI-native desktop manager for MikroTik RouterOS, from the [WireSage](https://github.com/wiresage) organization.

SageBox does what WinBox does for everyday work (connect to a router, look at it, change it) and adds four things WinBox does not have:

- a built-in agent that knows RouterOS and can explain, troubleshoot and draft changes
- views that the agent builds on demand from a catalog the app owns (no model-generated code is ever run)
- many routers in one window
- a change workflow where nothing reaches a router without the exact commands on screen, a script check, an explicit approval, RouterOS Safe Mode and a history entry

**Status: proof of concept, planning phase.** There is no runnable build yet. The plan and the decisions behind it are in the documents below; the build state is tracked in [PROGRESS.md](PROGRESS.md).

## Documents

- [docs/architecture.md](docs/architecture.md): what the PoC is made of and why
- [docs/adr/](docs/adr/): the five decision records (UI stack, agent runtime, generative UI protocol, RouterOS transport, packaging)
- [docs/provider-auth.md](docs/provider-auth.md): how each AI provider may be signed in to, and what the terms say
- [PROGRESS.md](PROGRESS.md): build plan, slices, how to resume

## Companion projects

SageBox is built on the rest of the WireSage stack:

- [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp): the agent's router tools
- [routeros-skills](https://github.com/wiresage/routeros-skills): the agent's RouterOS knowledge
- [routeros-lsp](https://github.com/wiresage/routeros-lsp): checks every RouterOS script before it is shown or applied

## License

[MIT](LICENSE)

MikroTik, RouterOS and WinBox are trademarks of MikroTik. This project is not affiliated with or endorsed by MikroTik.
