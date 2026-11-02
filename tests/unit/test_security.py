"""The protections of the local server: Host, token, Origin, headers."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from sagebox.app import create_app
from sagebox.security import COOKIE_NAME, CSP, TOKEN_HEADER, SecurityMiddleware
from sagebox.state import build_state

TOKEN = "t0ken-for-tests"
PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def client() -> TestClient:
    app = create_app(build_state(demo=True), token=TOKEN, port=PORT)
    return TestClient(app, base_url=ORIGIN, follow_redirects=False)


def auth() -> dict[str, str]:
    return {TOKEN_HEADER: TOKEN}


def test_a_foreign_host_header_is_refused(client: TestClient) -> None:
    for path in ("/api/health", "/"):
        response = client.get(path, headers={"Host": "evil.example:8765"})
        assert response.status_code == 421
        assert response.json()["code"] == "misdirected_request"


def test_the_wrong_port_in_the_host_header_is_refused(client: TestClient) -> None:
    assert client.get("/api/health", headers={"Host": "127.0.0.1:9999"}).status_code == 421


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_loopback_names_with_the_right_port_are_accepted(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": f"{host}:{PORT}"}).status_code == 200


def test_health_is_public_and_every_response_has_the_security_headers(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == CSP
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in CSP and "script-src 'self'" in CSP and "object-src 'none'" in CSP
    assert response.headers["cache-control"] == "no-store"


def test_the_api_needs_the_token(client: TestClient) -> None:
    assert client.get("/api/routers").status_code == 401
    assert client.get("/api/routers", headers={TOKEN_HEADER: "wrong"}).status_code == 401
    assert client.get("/api/routers", headers=auth()).status_code == 200


def test_a_non_ascii_token_header_is_an_unauthorized_not_a_crash(client: TestClient) -> None:
    response = client.get("/api/routers", headers={TOKEN_HEADER.encode(): "tök\xe9n".encode("latin-1")})
    assert response.status_code == 401


def test_the_landing_url_turns_the_token_into_a_cookie(client: TestClient) -> None:
    bad = client.get("/?t=wrong")
    assert bad.status_code != 302
    assert COOKIE_NAME not in bad.headers.get("set-cookie", "")

    good = client.get(f"/?t={TOKEN}")
    assert good.status_code == 302
    assert good.headers["location"] == "/"
    cookie = good.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}={TOKEN}")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert good.headers["referrer-policy"] == "no-referrer"

    # with the cookie the api works
    assert client.get("/api/routers").status_code == 200


def test_cookie_requests_that_change_things_need_an_allowed_origin(client: TestClient) -> None:
    client.cookies.set(COOKIE_NAME, TOKEN)
    body = {"title": "x", "host": "192.0.2.50"}
    assert client.post("/api/routers", json=body).status_code == 403
    assert client.post("/api/routers", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    response = client.post("/api/routers", json=body, headers={"Origin": ORIGIN})
    assert response.status_code == 201


def test_reading_with_a_cookie_does_not_need_an_origin(client: TestClient) -> None:
    client.cookies.set(COOKIE_NAME, TOKEN)
    assert client.get("/api/routers").status_code == 200


def test_header_authenticated_clients_need_no_origin(client: TestClient) -> None:
    response = client.post("/api/routers", json={"title": "y", "host": "192.0.2.51"}, headers=auth())
    assert response.status_code == 201


def test_the_ui_page_is_public_but_the_api_behind_it_is_not(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert client.get("/api/routers").status_code == 401


def test_there_are_no_interactive_docs(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path, headers=auth()).status_code == 404


def make_ws_app() -> Starlette:
    async def echo(websocket: WebSocket) -> None:
        await websocket.accept()
        await websocket.send_text("hello")
        await websocket.close()

    async def plain(request: object) -> PlainTextResponse:
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/api/x", plain), WebSocketRoute("/ws/echo", echo)])
    app.add_middleware(SecurityMiddleware, token=TOKEN, port=PORT)
    return app


def test_websockets_need_the_token_and_an_origin() -> None:
    client = TestClient(make_ws_app(), base_url=ORIGIN)
    host = {"Host": f"127.0.0.1:{PORT}"}  # the test client would otherwise send "testserver" for a websocket
    cookie = {"Cookie": f"{COOKIE_NAME}={TOKEN}"}
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/echo", headers=host):
        pass  # no token
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws/echo", headers={**host, **cookie}):
        pass  # right cookie, no Origin
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/echo", headers={**host, **cookie, "Origin": "https://evil.example"}),
    ):
        pass  # a foreign page
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/echo", headers={"Host": "evil.example:8765", **cookie, "Origin": ORIGIN}),
    ):
        pass  # DNS rebinding
    with client.websocket_connect("/ws/echo", headers={**host, **cookie, "Origin": ORIGIN}) as ws:
        assert ws.receive_text() == "hello"
    with client.websocket_connect("/ws/echo", headers={**host, TOKEN_HEADER: TOKEN}) as ws:
        assert ws.receive_text() == "hello"


def test_dev_origins_can_be_added() -> None:
    app = Starlette(routes=[Route("/api/x", lambda r: PlainTextResponse("ok"), methods=["GET", "POST"])])
    app.add_middleware(SecurityMiddleware, token=TOKEN, port=PORT, extra_origins=["http://localhost:5173"])
    client = TestClient(app, base_url=ORIGIN)
    client.cookies.set(COOKIE_NAME, TOKEN)
    assert client.post("/api/x", headers={"Origin": "http://localhost:5173"}).status_code == 200
    assert client.post("/api/x", headers={"Origin": "http://localhost:9999"}).status_code == 403
