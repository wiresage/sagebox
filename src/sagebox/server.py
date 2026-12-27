"""Running the web server on a background thread (the desktop window, ``sagebox serve`` and the tests share it)."""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass

import uvicorn

from sagebox.app import create_app
from sagebox.security import ServerAccess, new_token
from sagebox.server_config import ServerConfig
from sagebox.state import AppState

DEV_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")


@dataclass
class RunningServer:
    port: int
    token: str
    state: AppState
    _server: uvicorn.Server
    _thread: threading.Thread

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def url(self) -> str:
        """The address to open: it carries the token once, which the server turns into a cookie."""
        return f"{self.base_url}/?t={self.token}"

    def stop(self, timeout: float = 15.0) -> None:
        self._server.should_exit = True
        self._thread.join(timeout)
        self.state.close()


def start_server(
    state: AppState,
    *,
    port: int = 0,
    token: str | None = None,
    dev_origins: Sequence[str] = (),
    log_level: str = "warning",
    host: str = "127.0.0.1",
    server: ServerConfig | None = None,
) -> RunningServer:
    """Serve until ``stop``; a free port when ``port`` is 0.

    Without ``server`` this is the local app: loopback only, always. With it, it is server mode on ``host``.
    """
    if server is None and host != "127.0.0.1":
        raise ValueError("Only server mode listens on another address than 127.0.0.1.")
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # SO_REUSEADDR on Windows lets a second process bind a port that is already listening and take its connections.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # only rebinds a port in TIME_WAIT
    try:
        sock.bind((host, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    actual = int(sock.getsockname()[1])
    if server is None:
        token = token or new_token()
        app = create_app(state, token=token, port=actual, dev_origins=dev_origins)
    else:
        if state.auth is None:
            raise ValueError("Server mode needs a state with a sign-in.")
        token = ""
        access = ServerAccess(server.hosts, server.origins, state.auth.sessions, server.https)
        app = create_app(state, server=access)
    config = uvicorn.Config(
        app, log_level=log_level, log_config=None, lifespan="off", ws="websockets-sansio", timeout_graceful_shutdown=10
    )
    web = uvicorn.Server(config)

    async def serve() -> None:
        try:
            await web.serve(sockets=[sock])
        finally:
            await state.aclose()  # the agent runtime and the router tool process belong to this loop

    thread = threading.Thread(target=lambda: asyncio.run(serve()), name="sagebox-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not web.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("The SageBox server did not start.")
        time.sleep(0.02)
    return RunningServer(port=actual, token=token, state=state, _server=web, _thread=thread)
