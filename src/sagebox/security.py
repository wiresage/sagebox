"""Protection of the local web server.

The server listens on loopback, which is not enough: another program on the machine can connect, and a web page in the
user's browser can make requests to 127.0.0.1 (CSRF) or point a name it controls at 127.0.0.1 (DNS rebinding). So:

- the ``Host`` header must be the loopback address with the server's port (blocks DNS rebinding);
- ``/api`` and ``/ws`` need the per-launch token, as a cookie (set once by ``/?t=<token>``) or as ``X-SageBox-Token``;
- a request authenticated by cookie that changes something, and every WebSocket handshake, must come from an allowed
  ``Origin`` (blocks CSRF; a header token cannot be sent by a foreign page without a preflight);
- every response carries a strict content security policy and no-sniff, no-referrer and no-frame headers.
"""

from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import Sequence
from urllib.parse import parse_qs

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

COOKIE_NAME = "sagebox_token"
TOKEN_HEADER = "x-sagebox-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PUBLIC_API_PATHS = frozenset({"/api/health"})

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self' ws://127.0.0.1:* ws://localhost:* ws://[::1]:*; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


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
    def __init__(self, app: ASGIApp, *, token: str, port: int, extra_origins: Sequence[str] = ()) -> None:
        self.app = app
        self._token = token
        self._hosts = loopback_hosts(port)
        self._origins = loopback_origins(port, extra_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if headers.get("host", "") not in self._hosts:
            await self._reject(scope, send, 421, "misdirected_request", "Unexpected Host header.")
            return

        path: str = scope["path"]
        # The one URL that carries the token: it becomes a cookie and the browser is sent to the plain page.
        if scope["type"] == "http" and path == "/" and scope["method"] == "GET":
            offered = parse_qs(scope.get("query_string", b"").decode()).get("t", [""])[0]
            if offered and _same(offered, self._token):
                await self._redirect_with_cookie(send)
                return

        protected = path.startswith("/ws/") or (path.startswith("/api/") and path not in PUBLIC_API_PATHS)
        if protected:
            via_header = _same(headers.get(TOKEN_HEADER, ""), self._token)
            via_cookie = _same(_cookie(headers, COOKIE_NAME), self._token)
            if not (via_header or via_cookie):
                await self._reject(scope, send, 401, "unauthorized", "Open SageBox from the app or from the address it printed.")
                return
            needs_origin = scope["type"] == "websocket" or scope["method"] not in SAFE_METHODS
            if needs_origin and not via_header and headers.get("origin", "") not in self._origins:
                await self._reject(scope, send, 403, "bad_origin", "This request did not come from the SageBox page.")
                return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["Content-Security-Policy"] = CSP
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "no-referrer"
                out["X-Frame-Options"] = "DENY"
                out["Cross-Origin-Opener-Policy"] = "same-origin"
                if path.startswith("/api/") or path == "/":
                    out["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)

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
