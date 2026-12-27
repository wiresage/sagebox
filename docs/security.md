# Security

What SageBox protects, how, where a test checks it, and what it does not protect yet. This is a proof of concept: read the last section before you point it at a router you care about. To report a problem, see [SECURITY.md](../SECURITY.md).

## What is trusted

- **You**, at the keyboard of this computer, or signed in to your own server. Approval is a click in the app.
- **The app's own code and its pinned dependencies.**
- **Not trusted:** the model and its output, everything a router returns (names, comments, log lines, file names), generated views, other programs on this computer, web pages open in your browser, and the network between SageBox and a router.

## Controls

| Risk | Control | Checked by |
|---|---|---|
| The assistant changes a router | The model has no write tool. `propose_change` records a pending change; only the UI routes can approve, and approval needs the card's one-time nonce and the SHA-256 of the exact commands. The approved script is applied inside RouterOS Safe Mode, held until you keep it, reverted by a timer or when SageBox closes, and by RouterOS itself if SageBox crashes. | `test_no_agent_code_calls_the_approval_methods`, `test_changes.py`, `test_changes_lab.py` (real RouterOS 7.25) |
| A change does something the card does not show | The policy refuses reboot, shutdown, reset, backup restore, package and firmware changes, `/import`, `:execute`, stored script runs and downloads, read through the routeros-lsp resolver so abbreviations (`/sys reb`) are seen for what they are. A script with a masked secret (`***`) is refused. Commands the checker cannot place need a typed confirmation, and are refused when they contain a risky word or a bare word that starts one (`/sys rout upg`). | `test_changes.py` |
| A model or a form runs code | A generated view is data in A2UI v0.9 from a catalog SageBox owns: fourteen components, no HTML, style, script, URL or function call. The server refuses anything else and the renderer checks again. Markdown in answers is rendered as React elements only: raw HTML stays text, only `http` and `https` become links, and no image is fetched. A form button can only name a typed action that renders its command from a template after strict validation. An editable table calls one more typed action, `routeros.edit_row`, which accepts only the fields listed per table in `routeros/edits.py` (names, addresses, ports, MAC addresses and enums are checked, text is quoted) and which a view's own button cannot name. | `test_genui.py`, `test_routeros_edits.py`, `catalog.test.tsx`, `editable.test.tsx`, `Markdown.test.tsx` |
| Prompt injection through router data | The assistant's tools only read. Tool results are marked as data in the system prompt, and anything that matters still has to pass the approval card, which shows the exact commands. | `test_agent_tools.py` |
| The safety instructions are removed | SageBox's own instructions are files in the package: no route writes them, the owner's prompts come after them under a heading that says they cannot override them, and the server enforces approval whatever a model is told. | `test_prompts.py` |
| Secrets reach a model | Every user message, tool result and model output passes the redactor: known secrets (router passwords, provider keys) and patterns (`password=`, keys, private key blocks). mikrotik-mcp runs with its own secret hiding on. | `test_redaction.py`, `test_agent_chat.py`, `test_agent_copilot.py` |
| Secrets at rest | On a desktop, router passwords and provider keys live only in the OS keychain (service `sagebox`); without a keychain SageBox refuses to save one. On a server they are sealed with AES-256-GCM in the database (see below). No API route returns one. | `test_keychain.py`, `test_agent_providers.py`, `test_agent_api.py`, `test_server_mode.py` |
| Another program or a web page drives the local app | The server binds to 127.0.0.1 only, on a random port that no other process can share (`SO_EXCLUSIVEADDRUSE` on Windows). Every request needs the per-launch token, the `Host` header must be loopback and the right port, and a cookie-authenticated unsafe request or WebSocket needs a matching `Origin`. The page has a content security policy with `frame-ancestors 'none'`. The window shows only that page and sends links to other sites to your browser. | `test_security.py`, `test_server.py` |
| A router is impersonated | SSH host keys are pinned on first use, after you confirm the fingerprint; a different key blocks the connection before any credential is sent. The same holds for the router tools of mikrotik-mcp: its accept-any-key policy is replaced in the child process by the keys SageBox pinned, and routers without a pinned key are not given to it. | `test_routeros_session.py`, `test_agent_mcp.py` |
| The agent runtime reaches the host | The Copilot SDK runs in `mode="empty"` with only SageBox's tools and the skill reader. Every other permission request (shell, file, URL, MCP) is refused, GitHub tokens in the environment are removed, and telemetry is off. With a proxy that refused every connection, a chat attempted only the configured provider address. | `test_agent_runtime.py`, `test_agent_copilot.py` |
| A tool reads something it should not | `read_menu` takes a validated menu path and plain filters; the skill reader cannot leave a skill's folder and reads text files only; mikrotik-mcp tools are limited to reads by name and by its own read-only mode. | `test_agent_tools.py` |
| Lock-out after a bad change | Safe Mode, the auto-revert timer (default 120 s) and one change at a time per router. | `test_changes.py`, `test_changes_lab.py` |

## Server mode

`sagebox serve --host` and the container ([ADR 0006](adr/0006-web-deployment.md)). The controls above stay; these replace the launch token and the keychain.

| Risk | Control | Checked by |
|---|---|---|
| A stranger on the network | Every API route and WebSocket needs the owner's login session; only the page, the health check, the sign-in and the question "is there a sign-in" are open. A test walks every route of the app, so a new one cannot be forgotten. The server does not start without a password. | `test_server_mode.py`, `scripts/smoke_container.py` |
| The password is guessed | 12 characters at least, stored as scrypt; 5 tries a minute per address and 30 in 15 minutes in total, counted before the password is checked; one check at a time. | `test_server_mode.py` |
| The session is stolen or forged | 256-bit random token, only its hash kept, in memory; Secure, HttpOnly, SameSite=Strict cookie; new at every login; 12 hours idle and 7 days at most; signing out also closes open WebSockets. Plain HTTP to another machine is refused at start. | `test_server_mode.py` |
| Another site drives the page | The Host must be one that was configured and a change or a WebSocket needs an allowed Origin; a content security policy without third parties, `frame-ancestors 'none'`, and HSTS on HTTPS. | `test_server_mode.py`, `test_security.py` |
| Someone reads the data volume | Secrets are encrypted with a key that is not in it (a mounted file or an environment variable, which is removed from the environment once read, so child processes do not inherit it). A key file inside the data folder is refused. | `test_server_mode.py` |
| The container is broken into | Runs as uid 10001 with a read-only root filesystem, no capabilities and `no-new-privileges`; the image holds no build tools, no `claude` and no secrets; base images and actions are pinned. | `scripts/smoke_container.py` |

## What leaves this computer

- What you type, and what the assistant reads from a router (secrets masked), go to the provider you picked: GitHub Copilot, OpenAI, Anthropic or the server you named. Nothing else is sent by SageBox.
- The first chat downloads the Copilot runtime from GitHub. Building the installers downloads the RouterOS skills from GitHub.
- No telemetry, no crash reports, no update checks.

## What is kept on this computer

- Router records, settings, the owner's prompts, chat history and the change history are in a SQLite file in the data folder ([packaging.md](packaging.md) says where it is, `/data` in the container). Router passwords and provider keys are in the OS keychain, or on a server encrypted in that file, and nowhere else. Chats and prompts are not encrypted.
- The Copilot runtime keeps its own copy of each chat in `copilot/session-state` in the data folder, so that a chat continues after a restart with every message and tool result. It holds what the model saw, with secrets masked, and no provider key. Deleting a chat removes it (`v0.1.0-alpha.1` did not; delete the `copilot/session-state` folder to clean up after that build).

## Known gaps

- **The model can still be talked into a harmful but valid change.** The card is the defense: read the commands. There is no semantic review of what a change does to your network.
- **The redactor is pattern based.** A secret in an unusual shape, or in a free-text comment, can get through; masking known secrets and the common key names is a best effort, not a guarantee.
- **The installers are not signed or notarized**, and the Copilot runtime download is verified by the SDK, not by SageBox. See [packaging.md](packaging.md).
- **MNDP discovery** is tested with packets built from the documented layout, not captured from a real network.
- **Not tested against real services:** the Copilot sign-in path, OpenAI and Anthropic keys, a real model writing views. The tests use mock servers and scripted runtimes.
- **A local user who can read your process memory or your keychain session** can read the secrets SageBox holds. SageBox does not defend against an attacker who already runs as you.
- **No audit trail outside this computer:** the change history is a local SQLite table.
- **Server mode, one address for everybody:** through Docker's port publishing or a proxy, all clients look like one address, so enough wrong passwords from anywhere pause sign-in for up to 15 minutes.
- **Server mode, cookies and ports:** browsers do not separate cookies by port. Another web server on the same host name can see the SageBox session cookie; if you run software you do not trust on the same machine, give SageBox its own name with the HTTPS profile.
- **Server mode was tried on one machine** (Ubuntu 26.04, amd64, Chrome, the RouterOS lab and a mock model). No real model, no real network with MikroTik devices, and HTTPS through Caddy was not tried from another device.
