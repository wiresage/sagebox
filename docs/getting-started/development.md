# Development

Everything you need to build, run and test SageBox. [AGENTS.md](../../AGENTS.md) has the conventions and [architecture.md](../architecture.md) the design.

## Set up

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) 0.11 or newer (CI pins 0.13) and Node 22 or newer.

```bash
uv sync --frozen --extra desktop        # .venv from uv.lock, dev tools and PySide6 included
(cd frontend && npm ci)                 # the front end
uv run python scripts/sync_skills.py    # the newest RouterOS knowledge for the agent (downloads about 16 MB)
uv run pre-commit install               # once
```

`pyproject.toml` declares version ranges and `uv.lock` pins what CI and the installers use. Commit `uv.lock` with every dependency change (`uv lock`); CI fails a stale lock.

## Run it

```bash
uv run sagebox serve --demo             # the web server with two fake routers, no hardware; prints an address with a one-time token
uv run sagebox --demo                   # the same in the desktop window
uv run sagebox                          # the real app (your routers are saved in the user data folder, passwords in the OS keychain)
```

The demo mode uses an in-memory keychain and a throw-away database, and its assistant plays a script instead of calling a model. Ask it for "traffic" (two live charts), "a form to add a VLAN" (a generated form whose button proposes a change), "a VLAN" (a proposal) or the "status" of a router.

For front end work run the Vite dev server next to a backend:

```bash
SAGEBOX_TOKEN=devtoken uv run sagebox serve --demo --dev --port 8765   # open http://127.0.0.1:8765/?t=devtoken once
cd frontend && npm run dev                                              # then open http://127.0.0.1:5173/
```

`npm run build` writes the UI into `src/sagebox/web`, which the Python package serves and the installers include.

## Check it

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy      # lint, format, strict types
uv run python scripts/check_prose.py                                    # no em or en dashes in Markdown
uv run pytest -m "not integration"                                      # what CI runs on every push
(cd frontend && npm run lint && npm run typecheck && npm test)          # front end
uv run sagebox self-test                                                # the app starts, answers and renders its UI
```

`sagebox self-test` also runs against every frozen build in the release workflow.

Tests never touch your data folder or your keychain: each test gets a temporary data directory and an in-memory keychain (`tests/conftest.py`).

## Tests that need something outside the repository

Marked `integration`, skipped by CI, and skipped by themselves when what they need is missing.

- **A RouterOS lab.** Two RouterOS CHR containers: `routeros-docker/docker-compose.yml` in [mikrotik-mcp](https://github.com/wiresage/mikrotik-mcp), about two minutes to boot. Point the tests at them with `SAGEBOX_LAB_A=127.0.0.1:2222`, `SAGEBOX_LAB_A_USER`, `SAGEBOX_LAB_A_PASSWORD` (and the same with `B` for the second router, port 2223), and `SAGEBOX_LAB_ALLOW_WRITES=1` for the tests that change the router (always inside Safe Mode, and they clean up after themselves). Never point them at a real router.
- **The Copilot runtime.** `tests/integration/test_agent_copilot.py` starts the real runtime against a mock OpenAI server, with no key. The first run downloads the runtime (about 150 MB); set `COPILOT_CLI_EXTRACT_DIR` to a folder to keep it between runs.

```bash
uv run pytest -m integration
```

## Where things are

The layout is in [AGENTS.md](../../AGENTS.md). In short: `src/sagebox/routeros` talks to routers, `changes` is the change engine, `agent` the assistant, `genui` the catalog of generated views, `api` the HTTP and WebSocket routes, `desktop` the window; `frontend/src` is the React app and `frontend/src/genui` the A2UI renderer.

## Releasing

See [releasing.md](../releasing.md). Installers are explained in [packaging.md](../packaging.md).

## Server mode and the container

```bash
printf 'a password of your own\n' > /tmp/sagebox-password
openssl rand -base64 32 > /tmp/sagebox-key
SAGEBOX_PASSWORD_FILE=/tmp/sagebox-password SAGEBOX_SECRET_KEY_FILE=/tmp/sagebox-key SAGEBOX_DATA_DIR=/tmp/sagebox-data \
  uv run sagebox serve --host 127.0.0.1          # then http://localhost:8765
docker build -t sagebox:local .                   # the image, from this checkout
printf 'services:\n  sagebox:\n    image: sagebox:local\n    pull_policy: never\n' > /tmp/local.yml
python3 scripts/smoke_container.py -f docker-compose.yml -f /tmp/local.yml   # start it with compose and sign in
```

[docker.md](docker.md) says how to run it, and how to reach the RouterOS lab from a container.

