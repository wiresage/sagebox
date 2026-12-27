# Contributing

Thanks for helping. SageBox is a proof of concept, so the structure is small on purpose and decisions are written down: read [docs/architecture.md](docs/architecture.md) and the records in [docs/adr/](docs/adr/) before a large change, and add an ADR when you change one of those decisions.

## Setup

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) 0.11 or newer, Node 22.12 or newer (for the front end) and Docker (for the RouterOS lab, optional).

```bash
git clone https://github.com/wiresage/sagebox.git
cd sagebox
uv sync --frozen
uv run pre-commit install
uv run pytest -m "not integration"
```

The window needs Qt, which is an optional extra: `uv sync --frozen --extra desktop`. Without it you can still run the whole app in a browser with `uv run sagebox serve`.

## Everyday commands

| Task | Command |
|---|---|
| Run the checks CI runs | `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -m "not integration"` |
| Check prose | `uv run python scripts/check_prose.py` |
| Run the app with a fake router | `uv run sagebox serve --demo` |
| Run the desktop window | `uv run sagebox` (needs `--extra desktop`) |
| Front end with hot reload | `cd frontend && npm ci && npm run dev` |
| Front end checks | `cd frontend && npm run lint && npm run typecheck && npm test` |
| Update the lock after changing dependencies | `uv lock` and commit `uv.lock` |

## Where things go

| You want to | Change |
|---|---|
| Add an AI provider | one module under `src/sagebox/agent/providers/`, one line in its registry, one test |
| Give the agent a new read tool | `src/sagebox/agent/tools/`, annotated read-only, with a redaction test |
| Add a table view | a spec in `src/sagebox/routeros/views.py` and a route entry; the UI renders any spec |
| Add a component the agent can use in generated views | the JSON Schema in `src/sagebox/genui/catalog.json`, the React component in `frontend/src/genui/`, and a test; the contract test keeps both in step |
| Add a typed action for generated forms | `src/sagebox/genui/actions.py`, with strict validators and a command template |
| Add a database table or column | a new numbered file in `src/sagebox/db/migrations/` (never edit an applied one) |

## Rules that are easy to break

- The model never gets a write tool, and a change never reaches a router without an approval bound to the hash of the exact commands. See [AGENTS.md](AGENTS.md).
- RouterOS commands are built from templates and validated values, never from f-strings around untrusted text.
- Secrets only go to the OS keychain. Never to SQLite, files, logs or tests.
- Plain prose: no em dashes or en dashes in Markdown, comments or UI text.

## Testing

- `pytest -m "not integration"` needs no router and no network. RouterOS code is tested through the fake transport and exact command strings.
- Integration tests (`pytest -m integration`) use the RouterOS lab and skip themselves without it. See [docs/getting-started/development.md](docs/getting-started/development.md).
- A bug fix needs a test that fails without the fix.

## Commits and pull requests

- [Conventional Commits](https://www.conventionalcommits.org/): `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`, `ci`, `build`. Keep commits small and focused.
- Branches: `<type>/issue-<number>-<short-description>`, with a literal `#` instead of the number when there is no issue (`fix/issue-#-typo`). Quote such names in the shell.
- Open pull requests against `master`, one concern each, and reference the issue with `Closes #N`. During the proof of concept the maintainer also pushes straight to `master`.
- Releases are cut by pushing a version tag, see [docs/releasing.md](docs/releasing.md).

## Reporting problems

Open an issue with the SageBox version, your operating system and, for router problems, the RouterOS version. Remove passwords, keys and addresses you do not want to share. For a security problem follow [SECURITY.md](SECURITY.md) instead.
