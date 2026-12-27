"""The FastAPI application: API routes, the built UI and the security middleware."""

from __future__ import annotations

import platform
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from sagebox import __version__
from sagebox.api import agent as agent_routes
from sagebox.api import auth as auth_routes
from sagebox.api import changes as change_routes
from sagebox.api import extras
from sagebox.api import genui as genui_routes
from sagebox.api import prompts as prompt_routes
from sagebox.api import routers as router_routes
from sagebox.api.deps import State, install_error_handlers
from sagebox.secrets import keychain_available
from sagebox.security import SecurityMiddleware, ServerAccess
from sagebox.state import AppState

_NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>SageBox</title>
<body style="font-family:system-ui;max-width:42rem;margin:4rem auto;padding:0 1rem">
<h1>SageBox is running, but the UI is not built</h1>
<p>Build it with <code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>, or run the dev server with <code>npm run dev</code>.</p>
</body>"""


def web_dir() -> Path:
    """Where the built UI lives: ``sagebox/web`` inside the package (also inside a frozen app)."""
    return Path(__file__).parent / "web"


system = APIRouter(prefix="/api")


@system.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@system.get("/session")
def session(state: State) -> dict[str, Any]:
    server = state.auth is not None
    return {
        "version": __version__,
        "demo": state.demo,
        #: Whether secrets can be saved: a server has its own encrypted store, a desktop needs the OS keychain.
        "keychain": server or state.demo or keychain_available(),
        "mode": "server" if server else "local",
        "platform": platform.system(),
    }


def create_app(
    state: AppState, *, token: str = "", port: int = 0, dev_origins: Sequence[str] = (), server: ServerAccess | None = None
) -> FastAPI:
    """The local app needs ``token`` and ``port``; server mode needs ``server`` and a state built for it."""
    if (server is None) != (state.auth is None):
        raise ValueError("Server access and a state with a sign-in go together.")
    # No interactive docs: they load assets from a CDN, which the content security policy forbids.
    app = FastAPI(title="SageBox", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.sagebox = state
    install_error_handlers(app)
    app.include_router(system)
    app.include_router(auth_routes.router)
    app.include_router(router_routes.router)
    app.include_router(extras.router)
    app.include_router(agent_routes.router)
    app.include_router(change_routes.router)
    app.include_router(genui_routes.router)
    app.include_router(prompt_routes.router)

    web = web_dir()
    if (web / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse)
        def not_built() -> str:
            return _NOT_BUILT

    # Added last, so it is the outermost layer and sees every request first.
    app.add_middleware(SecurityMiddleware, token=token, port=port, extra_origins=dev_origins, server=server)
    return app
