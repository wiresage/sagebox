# AGENTS.md

Instructions for AI coding agents working in this repository. Humans should read [CONTRIBUTING.md](CONTRIBUTING.md); this file adds what an agent needs to know up front. `CLAUDE.md` points here.

## Project overview

SageBox is an AI-native manager for MikroTik RouterOS, a proof of concept from the WireSage organization (repository `wiresage/sagebox`, private). Since 2026-12-27 the main product is a self-hosted web app (`docker compose up`, one owner); the desktop app and `sagebox serve` stay working. It does what WinBox does for everyday work and adds a built-in agent, views the agent generates from a catalog the app owns, many routers in one window, and a change workflow with preview, approval, RouterOS Safe Mode and history.

- Python 3.11 or newer. FastAPI backend, React, Vite and TypeScript front end (`frontend/`), PySide6 window (optional extra `desktop`), SQLite. Secrets go to the OS keychain on a desktop and to an encrypted table in server mode.
- The agent runs on the GitHub Copilot SDK, with its bring-your-own-key mode for OpenAI and Anthropic; the "Claude plan" provider instead runs the person's own Claude Code CLI (`agent/claude_code.py`, `agent/mcp_http.py`; limits in [docs/provider-auth.md](docs/provider-auth.md)). Router tools come from [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp), knowledge from [routeros-skills](https://github.com/wiresage/routeros-skills), script checks from [routeros-lsp](https://github.com/wiresage/routeros-lsp).
- [uv](https://docs.astral.sh/uv/) is the toolchain (0.11 or newer; the CI pins 0.13). `pyproject.toml` declares ranges, `uv.lock` pins what CI and the installers use. Commit `uv.lock` with every dependency change (`uv lock`); CI fails a stale lock. Never edit `uv.lock` by hand.
- Read [docs/architecture.md](docs/architecture.md) and [docs/adr/](docs/adr/) before changing structure. [PROGRESS.md](PROGRESS.md) says what is built and keeps the build log; [docs/roadmap.md](docs/roadmap.md) says what comes next (phases 3 to 5). Keep both current.

## Setup commands

```bash
uv sync --frozen                                  # .venv from uv.lock, dev tools included
uv sync --frozen --extra desktop                  # also installs PySide6 for the window
uv run pytest -m "not integration"                # what CI runs
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python scripts/check_prose.py              # no em or en dashes in Markdown
uv run pre-commit install                         # once
cd frontend && npm ci && npm run dev              # UI with hot reload (needs `uv run sagebox serve --dev`)
uv run sagebox serve --demo                       # server with a fake router, no hardware needed
uv run sagebox serve --host 127.0.0.1             # server mode: needs SAGEBOX_PASSWORD_FILE and SAGEBOX_SECRET_KEY_FILE
docker build -t sagebox:local .                   # the image; scripts/smoke_container.py starts it and signs in
uv run sagebox                                    # the desktop window (needs the desktop extra)
```

Live tests need a RouterOS device. The lab is the one mikrotik-mcp ships (two RouterOS CHR containers under Docker, about two minutes to boot): `routeros-docker/docker-compose.yml` in that repository. Point SageBox at it with the `SAGEBOX_LAB_*` variables described in [docs/getting-started/development.md](docs/getting-started/development.md). Never connect a test to a real router.

## Project structure

```
src/sagebox/
  __main__.py          CLI: desktop (default), serve (--host for server mode), set-password, self-test, hidden helpers
  app.py               FastAPI application, security middleware, routes
  auth.py              server mode: password, sessions, login limit
  server_config.py     server mode: hosts, origin, password and key from the environment
  paths.py             per-user data directory
  db/                  SQLite connection, numbered migrations
  secrets/             OS keychain wrapper, encrypted store of server mode, redaction
  inventory/           router records (title, host, port, user; secrets live in the keychain)
  routeros/            SSH session, JSON reads, Safe Mode shell, terminal, MNDP, script check, fake router
  changes/             change requests, approval, apply, history
  agent/               providers, Copilot runtime adapter, tool plane, prompts (and the owner's, instructions.py), event stream
  genui/               A2UI catalog, validation, typed actions, live data feeds
  search/              in-memory index over menus, commands, parameters and live entities
  desktop/             PySide6 window
  web/                 built front end (generated, not committed)
  knowledge/skills/    bundled routeros-skills (generated, not committed)
frontend/              React app; src/genui holds the A2UI components
packaging/             PyInstaller spec and the installer scripts
tests/unit/            fast tests, no router and no network
tests/integration/     need the lab or another external service, marked `integration`
docs/                  architecture, ADRs, provider-auth, development, releasing, packaging, security
```

## Conventions

- Fully typed: `mypy --strict` on `src`. Formatted and linted with ruff, line length 130. Keep functions small and comments rare; explain why, not what.
- No em dashes or en dashes in prose (comments, docs, UI text). `scripts/check_prose.py` enforces it for Markdown.
- Pydantic models for everything that crosses the API. Never return a secret from an API route.
- Never build a RouterOS command from untrusted text with an f-string. Use the templates and the quoting helper in `routeros/`, and validate every value first (see the RouterOS rules below).
- mikrotik-mcp and routeros-lsp follow their newest release (the lock pins it, Dependabot raises it). Dependencies for the agent stack are pinned exactly (`github-copilot-sdk`, `a2ui-*`, `ag-ui-protocol`). Code that touches them lives in one module each (`agent/runtime.py`, `genui/`, `routeros/lsp.py`) so an upgrade stays local.
- The window shell contains no logic. Everything the UI does goes through the HTTP and WebSocket API.
- A runtime may keep the tool handlers of the turn that created its session: a handler must not capture anything that belongs to one turn.
- SageBox's own instructions stay in `agent/prompts/*.md`; anything the owner may switch off belongs in `agent/prompts/defaults/`. Never say the same thing in both.

## RouterOS behaviour that has caused bugs

These come from mikrotik-mcp's `AGENTS.md`. Check them before trusting a new command, and verify on the lab.

- A successful `add`, `set` or `remove` prints nothing. Any output from a write is a refusal, even without the word "error". Confirm with a count.
- A `set` or `remove` through `[find ...]` that matches nothing succeeds silently. Count first.
- Do not pass print positions as ids. They change with every print and every session. Use `*hex` ids or names.
- Quote enum values in `where` clauses (`protocol="udp"`).
- No interactive or streaming commands on exec channels (`follow`, `monitor` without `once`).
- `print as-value` returns a reduced property set; `print detail as-value` returns all of them. Reads use `:serialize to=json options=json.no-string-conversion`.
- Target RouterOS 7. `routing-mark` is now `routing-table`; do not copy v6 syntax.

## Testing instructions

- Run `uv run pytest -m "not integration"` before every commit. CI runs it on Linux (3.11, 3.12, 3.13), Windows and macOS (3.12).
- RouterOS code is tested with the fake transport (`routeros/fake.py`) and assertions on the exact command string. Cover the refusal path and the nothing-matched path as well as success.
- Integration tests use the lab, are marked `integration` and skip themselves when the lab variables are unset.
- The test keychain is the in-memory `MemorySecretStore`. A test must never touch the real keychain, and never the real data directory (use the `tmp_data_dir` fixture).
- A bug fix needs a test that fails without the fix.

## Security considerations

- The model has no write tool, no shell and no file access outside the bundled skills. A change reaches a router only through the change engine after a person approves it, bound to the SHA-256 of the exact commands. Keep it that way; a new agent tool must be read-only or create a proposal.
- Generated views use catalog components only. No component may accept HTML, script, style or a URL. Markdown rendering has raw HTML off.
- Everything sent to a model passes `secrets/redaction.py`. A new tool that can return secrets needs a redaction test with real router output.
- On a desktop secrets live only in the OS keychain, with no fallback. In server mode they live only in the encrypted store (`secrets/encrypted.py`), and the key never goes into the data folder. Do not log them and do not write them to fixtures or docs.
- Without `--host` the server binds to 127.0.0.1 and checks a per-launch token, `Host` and `Origin`. With it, every API route and WebSocket needs the owner's session, and `Host` and `Origin` must be configured ones. Do not loosen either for convenience; a new route outside `/api` and `/ws` would be public.
- [SECURITY.md](SECURITY.md) has the reporting process.

## Commit and push instructions

- [Conventional Commits](https://www.conventionalcommits.org/): `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `chore`, `ci`, `build`, `revert`, with an optional scope, for example `feat(routeros): pin SSH host keys on first use`. Small, focused commits.
- Set the commit email per repository: `git config user.email sir.jeff.nasseri@gmail.com`.
- During the proof of concept the maintainer asked for direct pushes to `master`, so agents push verified commits there (the web app work of 2026-12-27 was asked for as a pull request). When more people contribute, switch to pull requests with branches named `<type>/issue-<number>-<short-description>` (a literal `#` instead of the number when there is no issue; quote the name in the shell).
- Do not edit the version in `pyproject.toml`; the release workflow writes it.

## What CI does

- Every push to `master` and pull request: lint and types, unit tests on Linux, Windows and macOS, front end lint, types, tests and build.
- `container.yml`: a pull request builds the image and signs in to it. Pushes to `master` and `feat/web-app` and version tags publish `ghcr.io/wiresage/sagebox` (amd64, arm64) and the compose file as `ghcr.io/wiresage/sagebox-compose`, then start what was published.
- Installers are built by `release.yml` only for version tags (`v0.1.0-alpha.1`), manual dispatch and changes under `packaging/`, because the organization is on the GitHub Free plan and macOS minutes count ten times. Each build installs its installer and runs `sagebox self-test`. See [docs/releasing.md](docs/releasing.md) and [docs/packaging.md](docs/packaging.md).
- Nothing is published to PyPI or any other public registry. The packages on ghcr.io are private.
