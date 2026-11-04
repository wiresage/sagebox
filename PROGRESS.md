# PROGRESS

Last updated: 2026-11-04 (after the live Copilot check and the roadmap). This file lets work resume in a new session. Keep it current after every slice.

## State

**Phase 1 (research and plan) was approved on 2026-11-02. Phase 2 (build) is done:** S0 to S10 are finished and the pre-release `v0.1.0-alpha.1` is published. Three commits came after the tag (a docs correction, a test change and a fix for the messages shown when a model service refuses a token), so the installers lack that fix.

**The incoming phases** are in [docs/roadmap.md](docs/roadmap.md): 3 live model (parked by the maintainer on 2026-11-04, it needs a credential), 4 sign-in and distribution, 5 depth and design.

## How to resume

1. Read [docs/architecture.md](docs/architecture.md) and the five records in [docs/adr/](docs/adr/). [docs/provider-auth.md](docs/provider-auth.md) has the sign-in findings.
2. All slices below are done. Pick the next piece of work from [docs/roadmap.md](docs/roadmap.md).
3. Local setup (Windows 11 development machine): Python 3.13, Node 22.14, Docker Desktop, `gh` logged in as `jeff-nasseri`. The installed `uv` is 0.5.9, too old for this repository (`required-version >=0.11`, CI pins 0.13.x). The build sessions used a separate uv 0.13.6 (`python -m venv <dir>; <dir>/Scripts/pip install uv==0.13.6`) instead of updating the global one.
4. Commit email: `git config user.email sir.jeff.nasseri@gmail.com` per repository. Conventional Commits, small commits, push to `master` (the maintainer asked for direct pushes during the PoC).
5. Lab (RouterOS CHR in Docker, shared with mikrotik-mcp): start it with `docker compose -p routeros-docker -f B:\root\ops\mikrotik-mcp\mikroitk-mcp-repository\routeros-docker\docker-compose.yml -f B:\root\ops\mikrotik-mcp\health-check\lab-override.yml up -d`. RouterA is 7.25 (SSH 2222, REST 80, API 8728), RouterB is 7.23.8 (SSH 2223, REST 8081, API 8738). Credentials are in `B:\root\ops\mikrotik-mcp\inventory.yml`; never copy them into this repository.

## Slices

Each slice is a small series of commits. "Run" means the thing is started and looked at, not only tested.

- [x] **S0 Repository conventions.** `pyproject.toml` (hatchling, uv, extra `desktop`), ruff and mypy strict, pytest, pre-commit, `GitVersion.yml`, AGENTS.md, CLAUDE.md, CONTRIBUTING.md, SECURITY.md, issue and PR templates, Dependabot, CI skeleton. Done when CI is green on Linux, Windows and macOS for the empty package.
- [x] **S1 Storage and secrets.** SQLite and migrations, keychain wrapper with an in-memory test backend, router repository. Done when the unit tests pass.
- [x] **S2 RouterOS transport.** `RouterSession` (persistent SSH transport, host key pinning, JSON reads, version probe), dashboard data, error mapping, script check adapter. Integration tests against the lab. Done when a read of every dashboard value works on both lab routers and the unit tests use a fake executor.
- [x] **S3 Web server and UI shell.** FastAPI app with token, Host and Origin checks and CSP; React shell with router switcher, connection manager and dashboard; `sagebox serve`. Run in a browser.
- [x] **S4 Static views.** Interfaces, IP addresses, routes, firewall, DHCP leases, logs, generic read-only menu browser, terminal (xterm.js over SSH), settings, global search palette, MNDP neighbors (real packets captured from the lab become fixtures). Playwright smoke test.
- [x] **S5 Desktop shell.** PySide6 window, single-instance lock, `--self-test`. Run it on this machine and look at the window.
- [x] **S6 Agent.** Provider interface, Copilot SDK adapter in `mode="empty"`, keys in the keychain, redaction, tool plane (read-only mikrotik-mcp proxy, `list_routers`, `validate_routeros`, `read_skill_file`, bundled routeros-skills), chat UI and history, a mock OpenAI server for tests. First checks: a real provider call, and the runtime's network destinations during a BYOK chat. Done when a chat about a lab router works with the mock server and, when a key is available, with a live model. (Done with the mock server; no live model key or Copilot token was available.)
- [x] **S7 Change engine.** Change requests, state machine, approval bound to the command hash, Safe Mode apply with keep, revert and the auto-revert timer, history view, `propose_change`. Tested against the lab (including a crash of the client mid-apply).
- [x] **S8 Generative UI.** Catalog, validation, `render_ui`, renderer, typed action registry, demo 1 (traffic chart) and demo 2 (add a VLAN, through approval).
- [x] **S9 Packaging and release.** PyInstaller spec, frozen `--self-test`, installers for the three systems, `release.yml`, pre-release tag `v0.1.0-alpha.1`, Windows installer installed silently from the CI artifact, app launched.
- [x] **S10 Documentation and report.** README, final AGENTS.md, `docs/packaging.md`, `docs/security.md`, known gaps, final report.

## Definition of done, mapped

| Requirement | Slice |
|---|---|
| Private repo `wiresage/sagebox` with all repository files and green CI on three systems | planning (repo), S0 and S9 |
| Add a router, dashboard (identity, version, CPU, memory, uptime), browse interfaces, addresses, firewall rules, logs | S1 to S4 |
| Pick a provider, store a key, chat with the agent about the connected router using the WireSage tools and skills | S6 |
| At least two generative UI demos, one a configuration change through approval | S8 (with S7) |
| A tagged pre-release produces installers for all three systems | S9 |
| Launch SageBox on this machine | S5 and S9 |
| Final report | S10 |

## Pinned at decision time (2026-11-02)

| Package | Version | Note |
|---|---|---|
| `github-copilot-sdk` | 1.0.28 | runtime v1.0.105 downloaded on first use |
| `a2ui-core`, `a2ui-agent-sdk` | 0.5.0, 0.10.0 | A2UI spec v0.9.1 |
| `@a2ui/react`, `@a2ui/web_core` | 0.15.0 | |
| `ag-ui-protocol` | 1.0.0 | event models only |
| `mcp` | 2.3.0 | client, and what mikrotik-mcp needs |
| `mcp-server-mikrotik` | 0.26.2.0 | started read-only as a child process |
| `routeros-lsp` | 0.2.3 | adapter in `routeros/lsp.py` |
| `PySide6` | 6.12.0 | optional extra `desktop` |
| `pyinstaller` | 6.22.3 | |
| `paramiko` | 5.1.0 | mikrotik-mcp allows `>=3.5.1` |
| `fastapi`, `uvicorn`, `starlette` | 0.162.0, 0.54.0, 1.10.0 | |
| `keyring` | 25.7.0 | |
| React, Vite, TypeScript | 19.3.1, 8.3.5, 7.0.2 | Node 22.12 or newer |
| ruff, mypy, pytest, pre-commit | 0.17.3, 2.4.1, 9.2.0, 4.7.0 | |
| `uv` | 0.13.6 | |

Python 3.11 or newer (the Copilot SDK and Starlette 1.x require it). Test matrix: 3.11, 3.12 and 3.13 on Linux, 3.12 on Windows and macOS.

## Build log

- **S0:** project files, GitVersion, pre-commit (all hooks verified locally), AGENTS.md, CLAUDE.md, CONTRIBUTING.md, SECURITY.md, templates, Dependabot, CI. First CI run: lint, GitVersion, lockfile gate and the Linux and Windows test legs passed; the macOS leg waited a long time for a runner. Dependabot immediately opened a pull request (GitVersion action 4.7.0), which wasted a CI run: it is now limited to monthly, patch and minor, two pull requests.
- **S1:** SQLite with numbered migrations (`PRAGMA user_version`), keychain wrapper that refuses to work without a keychain, redactor (mikrotik-mcp patterns plus RouterOS keys), router inventory. 54 tests.
- **S2:** `routeros/` with SSH transport (host key checked before credentials are sent), JSON reads, command builders with quoting and validators, Safe Mode console, `/import` based apply and dry run, terminal channel, script check adapter, table view specs and an in-memory fake router (tests and demo mode). 127 unit tests, including a real in-process SSH server for host key and auth cases, and 34 integration tests that passed on both lab routers (7.25 and 7.23.8).
- **S3:** FastAPI app with the security middleware (Host, token, Origin, CSP, headers; 16 tests), router CRUD, connect with trust on first use, dashboard, table views and a read-only menu browser (secrets masked), `sagebox serve [--demo] [--dev]`, `SAGEBOX_TOKEN` to fix the token. React, Vite and TypeScript front end (router list, trust dialog, dashboard with live meters, sortable and filterable tables); 19 Vitest tests, ESLint and tsc clean. Looked at in the browser pane against the demo router. Notes: jsdom 30 needs Node 22.19 or newer, so jsdom is pinned to 26 (this machine has Node 22.14); TypeScript is pinned to 5.9 because typescript-eslint does not support 6.1 or newer yet; the Python TestClient sends `Host: testserver` for WebSockets, so WebSocket security tests set the Host header themselves.
- **S4:** MNDP parser and listener (starts lazily when the Discover dialog opens, so no firewall prompt at launch), in-memory search over views, the RouterOS command database (about 25,000 menus, commands and parameters from routeros-lsp) and the live rows of the router, a `Ctrl+K` palette, settings (theme, Safe Mode seconds, strict check), the terminal (xterm.js over a WebSocket to an SSH shell), Discover dialog. 178 Python tests and 23 Vitest tests pass; checked in the browser pane. Notes: the lab CHR containers use QEMU user-mode networking and never send MNDP, so MNDP is tested with packets built from the documented layout, not real captures (not verified on a real network). Playwright end-to-end tests were dropped from the plan: the API tests, the component tests and a `sagebox self-test` (S5) cover the same ground with less CI time. `window.location.hash = ...` trips a React lint rule, so navigation uses `location.assign`.
- **S5:** `sagebox` opens the PySide6 window (off-the-record profile, navigation limited to the local server, links to other sites go to the system browser, no new windows, all permission requests denied, single-instance lock, geometry remembered, menu with zoom and reload). `sagebox self-test` starts the demo app and checks the API, the built UI, the command database and the script check, then loads the UI in an offscreen Qt WebEngine view and waits for React to render (5 s on Windows, no visible window). The real window was launched on this machine in demo mode and closed cleanly. Notes: PySide6 6.12 splits WebEngine into separate wheels (`pyside6-webengine`), pulled in by the `PySide6` meta package; a windowed frozen app has no stdout or stderr, so `ensure_streams()` replaces them and uvicorn logging is configured by the app (`log_config=None`); the CI lint job installs the desktop extra so mypy checks the Qt code against the real stubs.
- **S6:** `agent/` with the provider interface (Copilot with the user's own token, OpenAI and Anthropic by API key, any OpenAI-compatible server), keys only in the keychain, the Copilot SDK adapter in `mode="empty"` (the only module that imports `copilot`), a chat service with SQLite history, redaction in both directions and a busy lock, AG-UI events over `/ws/chat/{id}`, a scripted runtime for tests and the demo mode, the tool plane (`list_routers`, `get_router_info`, `read_menu`, `validate_routeros`, `list_skill_names`, `read_skill_file`, plus the read tools of mikrotik-mcp through a child process), `scripts/sync_skills.py` (34 skills at the pinned commit), and in the UI an assistant panel (`Ctrl+J`) and the provider settings. The integration test runs the real runtime against a mock OpenAI server: tool round trip, reuse of the live session, replay of the history after a restart, masked secrets. 300 Python unit tests, 39 Vitest tests. Looked at in the browser pane against the demo assistant.
  - What the model sees (checked on the real runtime): the tools `skill` plus SageBox's own, no shell, file, URL or code tools; the system prompt starts with SageBox's identity (the runtime's identity, coding guidelines, `gh` and code search notes are replaced or removed); permission requests other than SageBox's tools are refused.
  - Network check: with a proxy that refuses every connection, a BYOK chat attempted only the configured base URL (6 retries) and no other host, including during 3 seconds of idle (telemetry is switched off with `COPILOT_TELEMETRY_DISABLED`). The first start downloads the runtime itself (about 150 MB). Not checked: the Copilot sign-in path, which needs a fine-grained GitHub token.
  - SageBox exposes only the mikrotik-mcp tools named `get_`, `list_`, `search_`, `check_` or `test_`, minus a short held-back list. An earlier version of this note called mikrotik-mcp's `clear_logs` an upstream bug. It is not: the tool never touches the router, it only explains that RouterOS cannot clear its log, so the read-only annotation is right (corrected on 2026-11-04 after reading its source).
  - mikrotik-mcp accepts any SSH host key. The child process replaces that policy with the keys SageBox pinned (a changed or unconfirmed key is refused before a credential is sent), and routers without a pinned key are not given to it. Tested through the real child against the in-process SSH server.
  - Bug found while looking at the demo: on Windows `SO_REUSEADDR` lets a second process bind a port that another one is already listening on and take its connections (an old demo server answered a new one's requests). The server now uses `SO_EXCLUSIVEADDRUSE` on Windows.
  - Bug found by a test: the path check of `sync_skills.py` let `skills/C:/x` through, which leaves the folder on Windows. Any part with a colon or a backslash is refused now.
- **S7:** `changes/` (engine, policy, models), `propose_change`, the approval routes and the UI. A proposal is checked (routeros-lsp, a policy on resolved command paths, the router's own `/import dry-run`), stored as `pending` and shown as a card in the chat and on the Changes page. Approval needs the card's one-time nonce and the SHA-256 of the exact commands; the engine uploads the script, imports it inside Safe Mode and holds it; keep commits, revert or the timer (setting, default 120 s) rolls back, closing SageBox reverts, and a crash is left to RouterOS (the next start marks the change reverted). One live change per router. The demo mode has a scripted assistant that proposes a VLAN. 56 change tests on the fakes plus 6 per lab router (RouterA 7.25, and RouterB 7.23.8 since 2026-11-04): dry run, apply then revert, apply then keep, a refused second line that leaves nothing behind, a client that vanishes mid-change. Looked at in the browser pane: ask for a VLAN, approve, see the countdown, keep.
  - The policy reads commands through the routeros-lsp resolver, so `/sys reb` is `/system reboot`. The command database comes from a CHR and lacks hardware-only menus (`/system routerboard`, `/system upgrade`); a statement it cannot place needs a typed confirmation and is refused when it contains reboot, shutdown, reset-configuration, upgrade or downgrade outside quotes. An abbreviated hardware-only command (`/sys rout upg`) can still pass with the typed confirmation: a known gap.
  - A script containing `***` is refused: a masked secret would be applied literally.
  - Lab note: RouterB (7.23.8) did not answer the SSH handshake after the lab containers restarted on 2026-11-02 (banner EOF), so S7 was first verified on RouterA only. On 2026-11-04 both routers answered again after Docker Desktop was started, and the session, change-engine and whole-agent lab tests passed on both (7.25 and 7.23.8).
- **S8:** `genui/` (catalog, checks, typed actions), the `render_ui` tool, `POST /api/genui/actions`, and in the front end `genui/` (the catalog with `@a2ui/react` 0.15.0, a view component, a live traffic chart, live tables, a renderer-side check). Demo 1: the demo assistant answers a request for traffic with a view of two live charts. Demo 2: it answers a request for a form with a VLAN form; the button runs the typed action `routeros.add_vlan`, which proposes a change that waits for approval on the host-drawn card. 66 Python tests and 21 Vitest tests for this slice; looked at in the browser pane. Details and deviations from the plan: ADR 0003, "As built".
  - A2UI's message processor accepts an unknown component, a missing child and a function call it has no function for; only an undeclared property is refused. `check.ts` refuses a whole view in those cases, and the server refuses them first.
  - The main bundle stays at 319 kB; the renderer is a lazy 337 kB chunk.
  - Not done: a real model writing a view (no key). The prompt text the model reads is in `genui/catalog.py` (`DESCRIPTION`) and the description of `render_ui`.
- **S9:** `packaging/` (PyInstaller spec with a windowed `SageBox` and a console `sagebox-cli`, drawn icons, Inno Setup script, dmg script, `.deb` and AppImage scripts, a container rehearsal for Linux), `release.yml`, and a self-test that now also starts the router tools process and checks the bundled files. The frozen Windows app passes the self-test and opens its window (title `SageBox` in real mode, `SageBox (demo)` in demo mode); the bundle is 502 MB unpacked after leaving out QML, debug resources and other locales (about 150 MB). The Linux rehearsal in an Ubuntu 22.04 container froze the app, passed the self-test, built a 217 MB `.deb` that `apt` installed (and whose installed copy passed the self-test) and a 235 MB AppImage. A manual-style run of the release workflow on `master` (no tag, nothing published) built and checked all three installers in CI: the Windows installer (170 MB: silent install, self-test of the installed copy, uninstall), the dmg (mounted, self-test of the copy inside) and the Linux packages (the `.deb` installed with `apt`, the AppImage run).
  - Found by the rehearsal: the Qt xcb plugin needs `libxkbfile1` and a few more libraries, now in the package dependencies and the runner setup. Ubuntu 24.04 restricts the user namespaces that Chromium's sandbox needs, so the `sagebox` launcher switches the sandbox off for SageBox's own local page there (`SAGEBOX_KEEP_SANDBOX=1` refuses).
  - Found by running it: the runtime was offered about 90 router tool definitions with every request. Tool search is on now, so the model sees its own tools plus a search tool (10 tools, 15 after one search). A full-stack lab test (real runtime, scripted model, real mikrotik-mcp child with pinned host keys, a real lab router) passes, on both lab routers since 2026-11-04.
  - macOS runners: `macos-latest` is macOS 26 now, and three times a macOS job waited 15 minutes for a runner and was cancelled without starting (in `ci.yml` and `release.yml`). `macos-15` (arm64) got a runner at once, and the whole macOS leg of the release workflow (freeze, self-test of the frozen app, dmg, mounting the dmg and the self-test of the copy inside) passed in 3 minutes. Both workflows use `macos-15` now. Jobs have timeouts so a hung one cannot burn ten times its time.
  - The installers are not signed. The Windows installer was not run by hand on this machine (the sandbox of the session did not allow running a downloaded installer); CI installs it silently and runs the installed copy's self-test.
- **Bug found by a test:** validators written with `re.match(r"...$")` accept a trailing newline (`$` matches before it). All validators use `fullmatch`.
- **Apply path changed from the plan:** instead of typing commands into the console one at a time, the approved script is uploaded over SFTP and run with `/import ... verbose=yes` inside Safe Mode (clean per-line errors, blocks work, no echo parsing). `/import ... dry-run` is a router-side check of command and parameter names. Needs the `ftp` policy. See ADR 0004.
- **Search:** the plan says FTS5; the S4 implementation uses an in-memory index instead (no SQLite extension needed, fast enough for the command database). `docs/architecture.md` is updated in S4.
- **Live Copilot check (2026-11-04):** the maintainer allowed one try with their GitHub CLI login. The runtime started and signed in with that OAuth token (`gho_`), but the Copilot service answered the first request (the model list) with HTTP 403, "unauthorized: not authorized to use this Copilot feature", and a chat turn ended with an authorization error. No chat with a real model has happened. It is not known whether the account has a Copilot plan or whether Copilot refuses this token type. The check found two weak messages: Settings said "Could not reach the service (JsonRpcError)" for a refusal, and the chat said only that the credentials may be invalid. Both now give the service's answer and what to check (`ProviderInfo.refusal_hint`), with tests for the parsing of the runtime's error, the Settings messages and the chat hint.
- **Finalization for the incoming phases (2026-11-04):** new `docs/roadmap.md` with phases 3 to 5 (what each needs from the maintainer, the work, when it is done). Statements that had gone stale were brought in line with the build: the MNDP fixtures sentence and the risk and question lists in `docs/architecture.md`, and the open checks of ADR 0002 (now with an "As built" section). Repository at that point: one branch (`master`), one tag (`v0.1.0-alpha.1` on `7e6cb94`), no open pull requests or issues.

## Findings from the research and spikes

- **mikrotik-mcp** has no lint, type check or pre-commit configuration; routeros-lsp has ruff and mypy. SageBox follows routeros-lsp there and adds pre-commit. mikrotik-mcp's `AGENTS.md` says never push to `master`; this repository follows the maintainer's instruction for the PoC instead.
- **mikrotik-mcp client:** SSH with one fresh connection per command, `AutoAddPolicy` (no host key check), text output, Safe Mode by an interactive shell. Its classes read global configuration at import time, so they are ported rather than imported. 96 of its 212 tools are annotated `READ`.
- **routeros-skills:** 34 skills, 17 MB, 1,956 files. The `references/` pages are MikroTik documentation and not MIT (see its `NOTICE.md`). On Windows a plain `git clone` of it leaves a half checkout with the default settings; `git -c core.longpaths=true` and a `git reset --hard` fixed it.
- **routeros-lsp:** pure Python, no dependencies. `routeros_lsp.analyze.analyze(text, scope=...)` returns findings with rule, severity and offsets. Its command database is from a 7.21.4 CHR.
- **Transport spike (lab):** REST median 16 to 19 ms and no Safe Mode; SSH with `:serialize` gives typed JSON, `print detail as-value` is needed for all properties, Safe Mode works through the interactive shell. Details in [ADR 0004](docs/adr/0004-routeros-transport.md).
- **Copilot SDK spike (mock server):** see [ADR 0002](docs/adr/0002-agent-runtime.md). `CopilotClient(env=...)` replaces the environment.
- **MNDP:** layout taken from the Wireshark dissector (big-endian type and length, a four byte header). Not yet checked against real packets.
- **GitHub:** the `wiresage` organization is on the Free plan, with no branch protection or secret scanning for private repositories and 2,000 Actions minutes a month.

## Open questions for the maintainer

None of these blocks the build.

1. A GitHub OAuth App or GitHub App owned by the organization for "Sign in with GitHub" (Copilot). Until then: a pasted fine-grained token.
2. A real provider key for live agent tests (never put it in the repository). Automated tests use a mock server. The `gh` login was tried on 2026-11-04 and refused by Copilot (HTTP 403); a fine-grained token with the Copilot Requests permission, or an OpenAI or Anthropic key, is still needed. The maintainer was asked for one on 2026-11-04 and said not now, so the test is parked (phase 3 of the roadmap).
3. routeros-skills references: they are bundled in the installers now (MikroTik's documentation keeps its own copyright; the notice ships with them). Keep that for a private PoC, decide again before a public release.
4. Make the repository public later? It would lift the Actions minute limit and make "Sign in with ChatGPT" possible.

## Known gaps

- **Not tested against real services** (nobody had a usable key or token; Copilot refused the maintainer's `gh` login on 2026-11-04): the Copilot sign-in path and the `model` default of the Copilot provider, OpenAI and Anthropic keys, and a real model writing views or proposing changes. The mock-model tests prove the plumbing, not the model's judgement. The system prompt and the `render_ui` description are untested with a real model and will need tuning.
- A chat that survives an app restart gets its history as text, not as the SDK's own session.
- No MAC-layer connections, no RoMON, no code signing or notarization, no auto-update, no MSI, `.rpm`, Linux arm64 or macOS Intel build.
- mikrotik-mcp itself still accepts any SSH host key; SageBox replaces that policy in its child process.
- RouterOS releases without `:serialize` are not supported. The lab tests (session, change engine, whole agent) run on both lab routers, 7.25 and 7.23.8; they all passed on 2026-11-04.
- An abbreviated hardware-only command (`/sys rout upg`) can pass the change policy with the typed confirmation.
- MNDP is tested with packets built from the documented layout, not captured from a network.
- The macOS build and the macOS and Linux installers were verified by CI only (Linux also in a container); nobody ran them on a Mac or a Linux desktop.
- [docs/security.md](docs/security.md) has the security side of this list.
