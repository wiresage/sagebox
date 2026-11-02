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
from sagebox.security import new_token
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
) -> RunningServer:
    """Listen on 127.0.0.1 (a free port when ``port`` is 0) and serve until ``stop``. Never binds another address."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        # SO_REUSEADDR on Windows lets a second process bind a port that is already listening and take its connections.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # only rebinds a port in TIME_WAIT
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    actual = int(sock.getsockname()[1])
    token = token or new_token()
    app = create_app(state, token=token, port=actual, dev_origins=dev_origins)
    config = uvicorn.Config(app, log_level=log_level, log_config=None, lifespan="off", ws="websockets-sansio")
    server = uvicorn.Server(config)

    async def serve() -> None:
        try:
            await server.serve(sockets=[sock])
        finally:
            await state.aclose()  # the agent runtime and the router tool process belong to this loop

    thread = threading.Thread(target=lambda: asyncio.run(serve()), name="sagebox-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("The SageBox server did not start.")
        time.sleep(0.02)
    return RunningServer(port=actual, token=token, state=state, _server=server, _thread=thread)
