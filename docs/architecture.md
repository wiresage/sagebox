# SageBox architecture

Status: the design of the proof of concept (PoC), written 2026-11-02 and updated to what was built on 2026-11-03. Where the build differs from the first plan, this text says what was built; the "As built" notes of the ADRs and [PROGRESS.md](../PROGRESS.md) have the reasons. The decisions are recorded in [docs/adr/](adr/). The build plan, the slices and the versions pinned at decision time are in [PROGRESS.md](../PROGRESS.md). Provider sign-in findings are in [provider-auth.md](provider-auth.md).

## 1. What SageBox is

SageBox is an AI-native desktop manager for MikroTik RouterOS. It does what WinBox does for day-to-day work (connect, look, change) and adds an agent that knows RouterOS, views that the agent builds on demand, many routers in one window, and a change workflow in which nothing reaches a router without the exact commands on screen and an explicit approval.

In scope for the PoC: add a router, a dashboard, tables for interfaces, IP addresses, routes, firewall rules, DHCP leases and logs, a terminal, settings, MNDP neighbor discovery, global search, a chat with the agent, two generative UI demos (one of them a configuration change that goes through approval), and installers for Windows, macOS and Linux built by CI.

Out of scope: full WinBox parity, MAC-layer connections, RoMON, polished visual design, code signing and notarization, auto-update.

## 2. WinBox 4 today, and where SageBox goes further

WinBox 4 is already native on Windows, macOS and Linux, so being cross-platform is not a reason to switch. The facts below come from the [WinBox 4 manual](https://manual.mikrotik.com/docs/7.25/management-tools/winbox/).

| Area | WinBox 4 | SageBox PoC |
|---|---|---|
| Connect | IP, IPv6, domain or MAC; saved list (`.cdb`); Neighbors tab (L2 discovery); RoMON | IP or domain, saved routers (SQLite plus OS keychain), MNDP neighbors. MAC and RoMON are out of scope |
| Many routers | One window per session ("Create new session"), workspaces | One window, a router switcher, the agent can read from any saved router |
| Search | Menu search, three characters minimum | One palette over menus, commands, parameters and the live data of connected routers |
| Changes | Applied at once; Safe Mode toggle; undo and redo (100 steps) | Propose, show exact commands, script check, approve, apply inside Safe Mode, keep or revert, history in SQLite |
| Help | The manual | An agent loaded with routeros-skills that explains, troubleshoots and drafts changes |
| Views | Fixed windows | Hand-built views plus views the agent generates from a catalog the app owns |
| Wire protocol | WinBox protocol on 8291 (ECSRP key exchange, AES128-CBC-SHA) | SSH on 22, host key pinned on first use |

WinBox is far ahead on breadth: every menu and every setting. The PoC covers a handful of hand-built views and a generic read-only menu browser. Breadth is later work.

## 3. System overview

```mermaid
flowchart LR
  subgraph Process["SageBox process (Python)"]
    Window["PySide6 window<br/>QtWebEngine"]
    subgraph Core["Core (FastAPI on 127.0.0.1)"]
      API["HTTP and WebSocket API"]
      Store["Routers, settings, history<br/>SQLite and OS keychain"]
      ROS["RouterOS sessions<br/>SSH, Safe Mode, terminal, MNDP"]
      Changes["Change engine<br/>check, approve, apply, history"]
      Gen["GenUI service<br/>A2UI catalog and actions"]
      Agent["Agent runtime<br/>Copilot SDK"]
      Tools["Tool plane<br/>read tools, skills, LSP,<br/>propose_change, render_ui"]
    end
  end
  UI["React UI<br/>hand-built views and A2UI renderer"]
  MCP["mikrotik-mcp<br/>child process, read-only"]
  RT["Copilot runtime<br/>child process"]
  LLM["OpenAI, Anthropic or Copilot"]
  Routers["RouterOS devices"]

  Window --> UI
  UI <-->|"HTTP and WebSocket<br/>token, Host and Origin checks"| API
  API --> Store
  API --> ROS
  API --> Changes
  API --> Gen
  API --> Agent
  Agent --> Tools
  Agent --> RT
  RT --> LLM
  Tools --> MCP
  MCP -->|"SSH 22"| Routers
  ROS -->|"SSH 22, UDP 5678"| Routers
  Changes --> ROS
```

On a desktop, one process hosts everything. The Qt event loop runs on the main thread and the web server runs on a background thread. `sagebox serve` starts the same server without Qt, which is how the UI is developed in a browser and tested end to end.

**Server mode** (`sagebox serve --host`, the container image) is the same app for a browser on the network ([ADR 0006](adr/0006-web-deployment.md)). The owner signs in with a password instead of the launch token (`auth.py`, `api/auth.py`), the accepted hosts and origins are configured (`server_config.py`), secrets are encrypted in the database instead of going to a keychain (`secrets/encrypted.py`), and what only a desktop can do is off.

The window is a thin shell: it loads `http://127.0.0.1:<port>/` and does nothing else. All logic sits behind the HTTP and WebSocket API, so the shell can be replaced (for example by pywebview) without touching the product.

## 4. Components

| Component | Module (`src/sagebox/`) | Responsibility |
|---|---|---|
| Desktop shell | `desktop/` | Window, single-instance lock, starts the server, `--self-test` |
| Web server | `app.py`, `api/` | FastAPI app, auth token, Host and Origin checks, CSP, REST and WebSocket routes, static UI |
| Storage | `db/` | SQLite connection, numbered migrations, repositories |
| Secrets | `secrets/` | OS keychain wrapper (no plaintext fallback), the encrypted store of server mode, redaction |
| Sign-in | `auth.py`, `server_config.py` | Server mode only: password, sessions, login limit, allowed hosts and origin |
| RouterOS | `routeros/` | SSH sessions, JSON reads, Safe Mode shell, terminal channel, SFTP, MNDP, script check |
| Inventory | `inventory/` | Router records (the mikrotik-mcp `DeviceConfig` model, with secrets moved to the keychain) |
| Change engine | `changes/` | Change requests, state machine, approval records, apply, history |
| Agent | `agent/` | Provider interface, Copilot SDK runtime, tool plane, prompts, event stream |
| GenUI | `genui/` | A2UI catalog, validation, typed actions, surface store |
| Search | `search/` | In-memory index over views, the RouterOS command database and the rows of the open router |
| Knowledge | `knowledge/` | The routeros-skills tree (generated at build time, not committed) |
| Frontend | `frontend/` | React, Vite and TypeScript app; built into `src/sagebox/web/` |

## 5. Data and secrets

**SQLite** (stdlib `sqlite3`, WAL mode) lives in the per-user data directory (`platformdirs`, app `SageBox`, author `WireSage`). Migrations are numbered SQL files applied in order and tracked with `PRAGMA user_version`. Main tables:

| Table | Holds |
|---|---|
| `routers` | id, title (unique, case-insensitive), host, SSH port, username, tags, region, pinned SSH host key fingerprint, notes |
| `settings` | key and JSON value (theme, default provider and model, Safe Mode auto-revert seconds, script check strictness) |
| `chat_sessions`, `chat_messages` | conversation history, one agent session per chat |
| `change_requests`, `change_events` | every proposed change with its commands, their hash, check findings, status and the timeline of what happened |
| `views` | generative views the user pinned (A2UI messages, catalog id) |
| `prompts` | the owner's system prompts and pre-prompts; an unedited default stores no text |
| `users`, `server_secrets` | server mode only: the password hash, and the encrypted secrets |

**Secrets** go to the OS keychain through `keyring` (Windows Credential Manager, macOS Keychain, Secret Service on Linux), service name `sagebox`. Entries: `router:<id>` for a router password, `provider:<id>` for an API key or token, `provider:copilot` holds the GitHub token for Copilot. If no keychain backend exists (for example a headless Linux box) the app refuses to store a secret and says why. There is no file or database fallback. The test suite uses an in-memory backend.

**What leaves the machine:** only the chat text and the tool results the agent asks for, after redaction (section 7.5), and only to the provider the user picked. SageBox adds no telemetry, and the Copilot runtime is started with its telemetry switched off.

## 6. RouterOS access

The transport is SSH ([ADR 0004](adr/0004-routeros-transport.md)). Reasons in short: Safe Mode and the terminal exist only on an interactive SSH or telnet console (the REST API has no `/safe-mode` command, checked on the lab), SFTP serves backups, one port and one credential cover everything, and RouterOS enables SSH by default.

**Reads.** One command per query, answered as JSON by the router itself:

```routeros
:put [:serialize to=json options=json.no-string-conversion [/ip/address/print detail as-value]]
```

`print detail as-value` returns every property with native types (numbers, booleans, arrays); plain `print as-value` returns a reduced set. The option stops RouterOS from turning strings that look like numbers into floats. Verified on RouterOS 7.23.8 and 7.25. The connect probe checks that `:serialize` works and shows a clear message on a release that lacks it. A parser for `print terse` is a possible fallback, not part of the PoC.

**Writes** never use this path. They go through the change engine (section 9). An approved change is uploaded over SFTP as a `.rsc` file and run with `/import file-name=... verbose=yes` inside Safe Mode. `/import` prints every statement with its line number and stops at the first error with `Script Error: ...`, so a failure names the exact line, blocks and long commands need no typing into a console that echoes them, and the exact approved text is what runs. The same file with `dry-run` lets the router check command and parameter names before approval (it does not check values). Both need the `ftp` policy for the SFTP upload.

**Sessions.** One persistent paramiko transport per router (keepalive, reconnect with backoff). Each query opens a short-lived channel, so a dashboard can poll every two seconds without paying a new login. Safe Mode and the terminal each own a dedicated interactive channel.

**Host keys.** First connect shows the SHA256 fingerprint and asks for confirmation (trust on first use). The fingerprint is stored with the router. A different key later blocks the connection until the user accepts the change. mikrotik-mcp accepts any key today (`AutoAddPolicy`); SageBox does not.

**Building commands.** Reads use fixed command templates. Any value that comes from a user or a model passes a validator and a quoting helper before it is placed in a command, and equality filters are limited to known property names. The rules in mikrotik-mcp's `AGENTS.md` apply: a write that prints anything is a refusal, positions are never used as ids, `[find]` that matches nothing succeeds silently, and enum values are quoted.

**Discovery.** `routeros/mndp.py` listens on UDP 5678 and sends the discovery request. The packet layout (a four byte header with a sequence number, then TLVs of 16-bit type and 16-bit length in network byte order; types 1 MAC, 5 identity, 7 version, 8 platform, 10 uptime, 11 software id, 12 board, 14 unpack, 15 IPv6, 16 interface name, 17 IPv4) follows the [Wireshark dissector](https://github.com/wireshark/wireshark/blob/master/epan/dissectors/packet-mndp.c). The lab containers use QEMU user-mode networking and never send MNDP, so the parser is tested with packets built from this layout, and a capture from a real network is still missing. Selecting a neighbor pre-fills the "add router" form. Connecting by MAC is out of scope.

**Lab.** The test lab is the one mikrotik-mcp ships (`routeros-docker/docker-compose.yml`, two RouterOS CHR containers in QEMU). SageBox integration tests read the lab addresses from environment variables, are marked `integration`, never run by default and never touch a real router.

## 7. The agent

### 7.1 Runtime

The agent runs on the GitHub Copilot SDK alone, with its bring-your-own-key mode for OpenAI and Anthropic ([ADR 0002](adr/0002-agent-runtime.md)). One Copilot session per chat. The client is created in `mode="empty"` with an explicit tool allowlist, so the model sees only the tools SageBox defines (checked in a spike on 2026-11-02: with the allowlist set to custom tools and the `skill` built-in, the model received exactly `skill` and the one custom tool, and no shell, file or web tool). Everything is behind two SageBox interfaces so the runtime or a provider can be replaced:

- `AgentRuntime`: `run(request) -> event stream`, `cancel(chat)`, `forget(chat)`, `list_models(provider)` and `close()`. The Copilot SDK implementation is the only real one in the PoC (a scripted one plays the demo mode and the tests). A LangGraph implementation is the documented fallback.
- `Provider`: id, label, auth kind, and `session_provider(settings, secret)`, which returns the SDK `provider` configuration (or the GitHub token) or says what is missing. The PoC registers `copilot`, `openai` and `anthropic`, plus a generic OpenAI-compatible entry (a base URL and an optional key), which covers Ollama and similar servers without extra code. Adding a provider is one module, one registry line and one test.

The runtime is a native executable that the SDK downloads on first use (v1.0.105 is 153 MB on Windows), verifies against a checksum file and caches. SageBox keeps it in its own data directory, shows progress, and supports `COPILOT_CLI_PATH` for offline installs. The client environment is built as `{**os.environ, ...}` because the SDK replaces the child's environment and an incomplete one made the runtime fail on Windows with Winsock error 10106.

**The owner's prompts.** SageBox's own instructions are the files in `agent/prompts/`; no route changes them. After them come the owner's system prompts, and pre-prompts go once with the first message (`agent/instructions.py`). A chat keeps the prompts it started with and the page says when they have changed since. The wording that asks for generated views is one of the shipped defaults, so it can be switched off.

The default system prompt of the runtime says "You are GitHub Copilot, an AI coding agent". SageBox replaces or customizes it so the agent presents as the SageBox assistant with its own rules (read first, never claim a change was made, always use `propose_change`).

### 7.2 Tool plane

| Tool | Source | Effect |
|---|---|---|
| Router read tools (the tools of mikrotik-mcp named `get_`, `list_`, `search_`, `check_` or `test_`, about 90, minus a short held-back list) | mikrotik-mcp started as a child process in read-only mode with secret hiding, reached through SageBox's own MCP client | Reads a router. Results pass SageBox redaction and a size limit before the model sees them |
| `list_routers`, `get_router_info`, `read_menu` | SageBox | Saved routers (no credentials), a router's identity and load, and any RouterOS menu as JSON through SageBox's own SSH session (validated path, plain filters, secrets masked) |
| `validate_routeros` | routeros-lsp | Checks a script, returns findings. Pure function |
| `propose_change` | SageBox | Creates a pending change request after the script check. Never touches a router |
| `render_ui` | SageBox | Submits a title, a flat component list and optional data. Validated against the SageBox catalog and wrapped in A2UI messages; errors go back to the model so it can retry |
| `list_skill_names`, `read_skill_file` | SageBox | Lists the bundled skills and reads a text file under the skills tree only (no path escapes) |
| `skill` | Copilot runtime, isolated built-in | Loads a `SKILL.md` |

SageBox proxies the MCP tools instead of handing the MCP server to the runtime. That keeps router passwords out of the runtime process, lets SageBox enforce the allowlist and redaction on every result, and gives one audit point. The mikrotik-mcp child is started by re-executing the SageBox executable with a hidden subcommand, which also works inside a frozen installer where no separate `python` exists. Write tools are not exposed to the model at all. Writes come only from the change engine after a person approves ([section 9](#9-change-workflow)).

The router tools are about 90 definitions, so the runtime's tool search is switched on: the model is offered SageBox's own tools and one search tool, finds a router tool by name or purpose, and calls it (checked against the real runtime: 10 tools in the first request, 15 after one search). A lab test runs the whole path against a real router with a scripted model: search, a router tool through the mikrotik-mcp child with pinned host keys, a read through SageBox's own session, and a skill.

### 7.3 Knowledge

[routeros-skills](https://github.com/wiresage/routeros-skills) is the agent's knowledge: each skill a `SKILL.md` (name and description in the prompt, body loaded on demand) plus generated `references/`. A build step (`scripts/sync_skills.py`) fetches its newest commit and unpacks it into `src/sagebox/knowledge/skills/`, which is ignored by git. Skill front matter, including `description` as the trigger text, is read by the runtime itself. Reference pages are opened through `read_skill_file`.

The reference pages are copies of MikroTik's documentation and are not covered by the MIT license (see routeros-skills `NOTICE.md`). Bundling them in installers of a private PoC is acceptable to me; before a public release decide between bundling and downloading on first run. This is listed in the open questions.

### 7.4 Script check

Every RouterOS script is checked with [routeros-lsp](https://github.com/wiresage/routeros-lsp) before it is shown or applied: in the `propose_change` tool, in the form actions of generated views, and again right before apply. The adapter in `routeros/lsp.py` is the only place that imports `routeros_lsp` (pinned version), so API changes stay in one file. Policy: `error` findings block the proposal (the agent gets the findings and can fix the script); `warning` findings are shown in the approval card; unknown-name findings are warnings in routeros-lsp by default because its command database comes from a CHR and lacks hardware-specific menus.

### 7.5 Redaction

Router data is redacted before it is sent to a model, in three layers:

1. mikrotik-mcp `--sensitive-hiding` in the child process.
2. SageBox's own redactor on every tool result. It starts from mikrotik-mcp's `sensitive.py` patterns and adds RouterOS keys seen in exports and prints: `password`, `passphrase`, `secret`, `private-key`, `preshared-key`, `psk`, `wpa-pre-shared-key`, `wpa2-pre-shared-key`, `auth-key`, `enc-key`, `community`, `token`, `api-key`, and PEM private key blocks.
3. Literal scrubbing of every secret SageBox itself holds (router passwords, provider keys, the GitHub token).

User-typed chat text is sent as typed. Configuration exports are made without `show-sensitive`. Redaction is covered by unit tests on the redactor, the tools and the chat service.

### 7.6 Streaming and history

The backend turns SDK events into a small event union that follows AG-UI names (`RUN_STARTED`, `TEXT_MESSAGE_CONTENT`, `TOOL_CALL_START` and `TOOL_CALL_RESULT`, `RUN_ERROR`, `RUN_FINISHED`, and `CUSTOM` events named `sagebox.status`, `sagebox.change` and `sagebox.ui` for the approval cards and the generated views) and sends it over one WebSocket. The event models come from the `ag-ui-protocol` package. Messages and tool calls are stored in SQLite. The runtime's own session state is kept in a SageBox directory (`base_directory`), not in the user's `~/.copilot`.

### 7.7 Prompt injection

Router data is attacker-controllable text: log lines, interface comments, DHCP host names, identities. The design assumes the model can be talked into anything and keeps the damage bounded: the agent has no write tool, no shell, no file access outside the skills tree and no network tool; every change needs a person to read the commands and click approve; tool results are marked as data in the prompt; and generated views can only use catalog components, so they cannot run code or load remote content.

## 8. Generative UI

A2UI v0.9.1 is the declarative protocol, rendered by `@a2ui/react` and `@a2ui/web_core` against a catalog that SageBox owns ([ADR 0003](adr/0003-generative-ui-protocol.md)). A2UI and its renderers are version 0.x and change quickly, so every version is pinned exactly and all A2UI code sits in `src/sagebox/genui/` and `frontend/src/genui/`.

**Messages.** `createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface` from the agent; `action` events back from the UI. Components form a flat list with ids, and bind to a data model by JSON Pointer.

**Catalog.** Fourteen components: `Text`, `Row`, `Column`, `Card`, `Modal`, `Divider`, `Button`, `TextField`, `SelectField`, `StatCard`, `DataTable` (editable on some tables), `Details` (the properties of one object), `LineChart` and `CodeBlock` (read-only RouterOS text). `Tabs`, `CheckBox`, `BarChart` and `RouterField` of the first plan were not needed for the demos. Charts and tables take a `source` property that names a read-only data feed the backend serves (for example `interface-traffic` with a router and interface list) instead of embedding data, so a live traffic chart is declarative and the agent never handles the samples. The catalog is one JSON Schema file, `src/sagebox/genui/catalog.json`. The Zod definitions in the frontend are checked against it by a test, so the two sides cannot drift.

**Safety rules.** No component accepts HTML, script, style or a URL. Markdown rendering has raw HTML turned off. The local function `openUrl` is not in the catalog. Messages are validated twice: in `render_ui` before they reach the UI, and by the renderer again.

**Actions.** A button's `action.event.name` is looked up in a server-side registry of typed actions (`routeros.add_vlan`, `routeros.set_identity` and so on). Each action validates its inputs with strict patterns and renders the RouterOS command from a template. A form therefore never carries a script supplied by the model; the model only chooses the layout. Free-form scripts come in through `propose_change`, with the same checks and the same approval.

**Approval card.** The approval card is a host component rendered by the SageBox shell, not by the catalog. A generated view cannot draw or fake it.

**Demos for the PoC.**

1. Read only: "chart traffic per interface" produces a `LineChart` bound to the `interface-traffic` feed.
2. Change with approval: "form to add a VLAN" produces a form; submitting it creates a change request; the approval card shows the exact command, the script check result and a Safe Mode toggle; approval applies it in Safe Mode; the user keeps or reverts.

## 9. Change workflow

```mermaid
stateDiagram-v2
  [*] --> Draft: agent proposes or a form is submitted
  Draft --> Invalid: script check finds errors
  Invalid --> [*]
  Draft --> Pending: checks pass, shown in the UI
  Pending --> Rejected: user rejects
  Pending --> Approved: user approves
  Approved --> Applying: Safe Mode session opened
  Applying --> Failed: a command is refused
  Applying --> Applied: all commands ran, held by Safe Mode
  Applied --> Committed: user keeps the changes
  Applied --> RolledBack: user reverts, timer ends or app closes
  Failed --> RolledBack
  Rejected --> [*]
  Committed --> [*]
  RolledBack --> [*]
```

- **Exact commands.** The approval card shows the commands as they will be sent, one per line, with the router title, the script check findings, the router's own dry-run answer and a warning for commands that Safe Mode cannot protect (a reboot, a configuration reset, a backup restore, package changes). Those need a typed confirmation and run outside Safe Mode.
- **Bound to a hash.** Approval stores the SHA-256 of the exact command text. Apply refuses to run text with a different hash. Only the UI can approve; the API route for approval requires the local session token and a one-time nonce issued with the card, and no agent tool can call it.
- **Safe Mode.** Apply uploads the approved script, opens an interactive console on its own connection, takes Safe Mode (Ctrl+X, as mikrotik-mcp's `SafeModeManager` does; on the lab, enabling took 1.1 s and closing 2.0 s) and runs `/import`. It stops at the first error and reports the line. The console stays open while the user checks the result. Keep sends Ctrl+X again and commits. Revert closes the session and RouterOS rolls back. If SageBox crashes the connection drops and RouterOS rolls back on its own, so a crash is safe. A countdown (default 120 seconds, a setting) reverts automatically when nobody decides.
- **History.** Every transition is a `change_events` row with a timestamp. The history view lists requests, the commands, who approved (the local user), the output and the final state.

## 10. Safety model

| Risk | Mitigation |
|---|---|
| The agent changes a router | No write tool exists for the model. Writes need an approval bound to the command hash and run in Safe Mode where possible |
| The agent or a generated view runs code | Declarative catalog only. No HTML, script or URL in any component. Never `eval`. Markdown has raw HTML off |
| Prompt injection through router data | Read-only tools, no shell or network tool, tool output treated as data, approval gate, exact commands shown verbatim |
| Secrets reach the LLM | Three-layer redaction (section 7.5), exports without `show-sensitive` |
| Secrets stored in the clear | OS keychain only, no fallback; SQLite holds no secret |
| Another local program or web page drives the UI | Loopback only, random port, per-launch token, `Host` and `Origin` checks, CSP with `frame-ancestors 'none'`, no CORS |
| A router's SSH key changes | Pinned on first use; mismatch blocks |
| The runtime gets host access | `mode="empty"` plus allowlist, checked by a test that lists the tools the model receives |
| Lock-out after a bad change | Safe Mode, auto-revert timer, crash-safe by design |
| Third-party code in the app | Dependencies pinned by lockfiles, Dependabot, license review (section 12) |

## 11. Repository, tooling and conventions

SageBox mirrors the WireSage repositories. Where mikrotik-mcp has no equivalent, routeros-lsp supplies the convention.

| Topic | Convention | Taken from |
|---|---|---|
| Layout | `src/sagebox/`, `tests/unit`, `tests/integration`, `docs/`, `.github/workflows/`, `AGENTS.md` first | mikrotik-mcp |
| Build and tools | Python 3.11+, uv with a committed `uv.lock`, hatchling, dependency groups, `uv sync --frozen` in CI | mikrotik-mcp |
| Lint and types | ruff (lint and format, line length 130, rule set `E F W I UP B SIM RUF`), mypy strict on `src` | routeros-lsp (mikrotik-mcp has neither) |
| Pre-commit | ruff, ruff-format, mypy, `uv lock --check`, a check that forbids em dashes in Markdown | new (neither repo has it) |
| Tests | pytest, markers `integration` and `slow`, CI runs `-m "not integration"`, fake executors for RouterOS, a lab for integration | mikrotik-mcp |
| Commits | Conventional Commits, small focused commits | all three |
| Branches (when PRs are used) | `<type>/issue-<number>-<description>`, literal `#` without an issue | mikrotik-mcp |
| Version | GitVersion from commit messages, placeholder `0.0.0` in `pyproject.toml`, CI writes the real value | mikrotik-mcp |
| Prose | Plain sentences, no em dashes | routeros-lsp, routeros-skills |

During the PoC the maintainer asked for direct pushes to `master`. AGENTS.md says so, and says to switch to pull requests once the repository has more than one contributor.

## 12. Packaging, CI and release

Installers are built with PyInstaller (one-directory bundles) and one native wrapper per platform ([ADR 0005](adr/0005-packaging-and-release.md)): an Inno Setup `.exe` on Windows, a `.dmg` on macOS, a `.deb` and an AppImage on Linux. PyPI and every other public registry are not used. A version tag (`v0.1.0-alpha.1`) triggers the release workflow, which builds the installers on all three systems and publishes them, with checksums, to this repository's GitHub Releases as a pre-release when the tag has a suffix. Code signing and notarization are documented TODOs.

**CI** (GitHub Actions) on every push and pull request: lint and types (ruff, mypy, `uv lock --check`, the prose check, `tsc`), unit tests on Linux (3.11, 3.12, 3.13), Windows and macOS (3.12), frontend tests and build, and the `sagebox self-test`, which starts the app in demo mode and renders its UI. A Playwright smoke test was dropped: the API tests, the component tests and the self-test cover the same ground. Installer builds (`release.yml`) run for tags, manual dispatch and changes under `packaging/`; each one installs its installer and runs the self-test of the installed copy.

**Minutes.** The `wiresage` organization is on the GitHub Free plan, which gives private repositories 2,000 Actions minutes per month, with Windows counted twice and macOS ten times. A full installer run on all three systems is roughly 200 billed minutes, so installer builds are deliberately not run on every push. Making the repository public (public repositories are free), buying minutes or adding a self-hosted runner removes the limit.

**Licenses.** PySide6 is LGPL-3.0 and paramiko is LGPL-2.1; one-directory bundles keep them as separate libraries, which satisfies the relink requirement. PyInstaller is GPL-2.0 with a bootloader exception that allows bundling. The Copilot runtime is downloaded from GitHub on first use and is not redistributed by SageBox. routeros-skills references: see 7.3.

## 13. Risks and open questions

Risks that the first slices had to retire. Where the status changed after the build, the item says so:

1. **A2UI maturity.** Everything is 0.x and published daily (`@a2ui/react` 0.15.0 and `a2ui-core` 0.5.0 appeared on 2026-11-02). Mitigation: exact pins, one isolated module per side, the catalog as our own JSON Schema, a contract test.
2. **Copilot runtime.** A 153 MB binary fetched on first use, owned by GitHub. Mitigation: the `AgentRuntime` interface, `COPILOT_CLI_PATH` for offline installs, a network check during a chat to confirm that only the chosen provider is contacted. Status: done in slice S6 for a BYOK chat against a mock server (only the configured base URL was contacted); not repeated with a real provider.
3. **QtWebEngine in CI and in frozen bundles.** Mitigation: Qt stays out of unit tests, `--self-test` starts the server and loads the page without a visible window, and a manual dispatch job runs the frozen app.
4. **macOS and Linux installers cannot be run on the development machine** (Windows 11). Mitigation: Linux packaging is rehearsed in a local container; macOS is verified only by CI and by whoever has a Mac. Status: still open, nobody has run the macOS or Linux installers on a real desktop (phase 4 in [roadmap.md](roadmap.md)).
5. **Free-plan CI minutes** (section 12).

Questions only the maintainer can answer, none of which blocks the build (the work behind them is in [roadmap.md](roadmap.md)):

1. A GitHub OAuth App or GitHub App registered by the organization would give a "Sign in with GitHub" button for Copilot. Until then the PoC takes a fine-grained token (`github_pat_`) pasted into settings.
2. Real provider keys are needed to try the agent against a live model. Automated tests use a local mock server that speaks the OpenAI protocol. Status: still open. Copilot refused the maintainer's `gh` login on 2026-11-04 and the maintainer parked the test.
3. Bundle the routeros-skills references or download them on first run? (7.3) Status: decided for the proof of concept. They are bundled, and the installers carry MikroTik's notice. Decide again before a public release.
4. Is "Sign in with ChatGPT" worth pursuing once the repository is public? ([provider-auth.md](provider-auth.md))
