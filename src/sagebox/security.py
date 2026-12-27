"""Protection of the web server, in both of its modes.

Listening on loopback is not enough: another program on the machine can connect, and a web page in the user's browser can make
requests to 127.0.0.1 (CSRF) or point a name it controls at 127.0.0.1 (DNS rebinding). So, in both modes:

- the ``Host`` header must be one the server was started for (blocks DNS rebinding);
- ``/api`` and every WebSocket need authentication;
- a request authenticated by cookie that changes something, and every WebSocket handshake, must come from an allowed
  ``Origin`` (blocks CSRF);
- every response carries a strict content security policy and no-sniff, no-referrer and no-frame headers.

The local mode (desktop window and ``sagebox serve``) accepts loopback only and authenticates with a per-launch token, as a
cookie (set once by ``/?t=<token>``) or as ``X-SageBox-Token``. Server mode (``sagebox serve --host``) authenticates with the
login session of the owner and accepts the host names it was configured with.
"""

from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import parse_qs

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sagebox.auth import Sessions

COOKIE_NAME = "sagebox_token"
SESSION_COOKIE = "sagebox_session"
TOKEN_HEADER = "x-sagebox-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PUBLIC_API_PATHS = frozenset({"/api/health", "/api/auth/status"})
#: In server mode the login itself has to be reachable without a session. It still needs an allowed Origin.
PUBLIC_SERVER_API_PATHS = PUBLIC_API_PATHS | {"/api/auth/login"}

_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
    "connect-src {connect}; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
CSP = _CSP.format(connect="'self' ws://127.0.0.1:* ws://localhost:*")
SERVER_CSP = _CSP.format(connect="'self'")


@dataclass(frozen=True)
class ServerAccess:
    """Who may talk to a server-mode server."""

    hosts: frozenset[str]
    origins: frozenset[str]
    sessions: Sessions
    https: bool


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _same(offered: str, expected: str) -> bool:
    """Constant-time comparison that also accepts non-ASCII input (``compare_digest`` on str would raise)."""
    return hmac.compare_digest(offered.encode("utf-8"), expected.encode("utf-8"))


def loopback_hosts(port: int) -> frozenset[str]:
    return frozenset({f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"})


def loopback_origins(port: int, extra: Sequence[str] = ()) -> frozenset[str]:
    return frozenset({f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}", *extra})


class SecurityMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        token: str = "",
        port: int = 0,
        extra_origins: Sequence[str] = (),
        server: ServerAccess | None = None,
    ) -> None:
        self.app = app
        self._server = server
        self._token = token
        if server is None:
            if not token:
                raise ValueError("The local server needs a token.")
            self._hosts = loopback_hosts(port)
            self._origins = loopback_origins(port, extra_origins)
            self._public = PUBLIC_API_PATHS
            self._csp = CSP
        else:
            self._hosts, self._origins = server.hosts, server.origins
            self._public = PUBLIC_SERVER_API_PATHS
            self._csp = SERVER_CSP

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if headers.get("host", "") not in self._hosts:
            await self._reject(scope, send, 421, "misdirected_request", "Unexpected Host header.")
            return

        path: str = scope["path"]
        websocket = scope["type"] == "websocket"
        # The one URL of the local mode that carries the token: it becomes a cookie and the browser is sent to the plain page.
        if self._server is None and not websocket and path == "/" and scope["method"] == "GET":
            offered = parse_qs(scope.get("query_string", b"").decode()).get("t", [""])[0]
            if offered and _same(offered, self._token):
                await self._redirect_with_cookie(send)
                return

        via_header = False
        session = ""
        if websocket or path.startswith("/api/") or path.startswith("/ws/"):
            if path not in self._public or websocket:
                if self._server is None:
                    via_header = _same(headers.get(TOKEN_HEADER, ""), self._token)
                    if not (via_header or _same(_cookie(headers, COOKIE_NAME), self._token)):
                        await self._reject(
                            scope, send, 401, "unauthorized", "Open SageBox from the app or from the address it printed."
                        )
                        return
                else:
                    session = _cookie(headers, SESSION_COOKIE)
                    if self._server.sessions.user(session) is None:
                        await self._reject(scope, send, 401, "unauthorized", "Sign in to SageBox.")
                        return
            needs_origin = websocket or scope["method"] not in SAFE_METHODS
            if needs_origin and not via_header and headers.get("origin", "") not in self._origins:
                await self._reject(scope, send, 403, "bad_origin", "This request did not come from the SageBox page.")
                return

        if websocket and session:
            receive, send = self._while_signed_in(session, receive, send)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["Content-Security-Policy"] = self._csp
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "no-referrer"
                out["X-Frame-Options"] = "DENY"
                out["Cross-Origin-Opener-Policy"] = "same-origin"
                if self._server is not None and self._server.https:
                    out["Strict-Transport-Security"] = "max-age=31536000"
                if path.startswith("/api/") or path == "/":
                    out["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)

    def _while_signed_in(self, session: str, receive: Receive, send: Send) -> tuple[Receive, Send]:
        """An open WebSocket stops working the moment its session is signed out or expires."""
        assert self._server is not None
        sessions = self._server.sessions
        closed = False

        async def close() -> None:
            nonlocal closed
            if not closed:
                closed = True
                await send({"type": "websocket.close", "code": 1008})

        async def checked_receive() -> Message:
            message = await receive()
            if message["type"] == "websocket.receive" and sessions.user(session, touch=False) is None:
                await close()
                return {"type": "websocket.disconnect", "code": 1008}
            return message

        async def checked_send(message: Message) -> None:
            if closed:
                return
            if message["type"] == "websocket.send" and sessions.user(session, touch=False) is None:
                await close()
                return
            await send(message)

        return checked_receive, checked_send

    async def _reject(self, scope: Scope, send: Send, status: int, code: str, message: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = json.dumps({"code": code, "message": message}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def _redirect_with_cookie(self, send: Send) -> None:
        cookie = f"{COOKIE_NAME}={self._token}; Path=/; HttpOnly; SameSite=Strict"
        await send(
            {
                "type": "http.response.start",
                "status": 302,
                "headers": [
                    (b"location", b"/"),
                    (b"set-cookie", cookie.encode()),
                    (b"cache-control", b"no-store"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-length", b"0"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b""})


def _cookie(headers: Headers, name: str) -> str:
    for part in headers.get("cookie", "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return ""
