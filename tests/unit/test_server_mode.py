"""Server mode: sign-in, the protections around it, and secrets that are sealed on disk."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sagebox.auth import Authenticator, LoginLimiter, NoPassword, PasswordStore, Sessions, hash_password, verify_password
from sagebox.db import Database
from sagebox.secrets.encrypted import EncryptedSecretStore, WrongSecretKey
from sagebox.security import SERVER_CSP, SESSION_COOKIE, TOKEN_HEADER, ServerAccess
from sagebox.server import start_server
from sagebox.server_config import ConfigError, load_config, take_secret_key
from sagebox.state import AppState, build_state

PASSWORD = "correct horse battery staple"
KEY = "k" * 44
PUBLIC = "https://sagebox.test"
ORIGIN = {"Origin": PUBLIC}
ROUTER_PASSWORD = "router-pass-8841"
API_KEY = "sk-test-provider-key-7719"


@pytest.fixture
def password_file(tmp_path: Path) -> Path:
    path = tmp_path / "password"
    path.write_text(PASSWORD + "\n", encoding="utf-8")
    return path


@pytest.fixture
def state(tmp_data_dir: Path, password_file: Path) -> AppState:
    tmp_data_dir.mkdir(parents=True, exist_ok=True)
    config = load_config({"SAGEBOX_PUBLIC_URL": PUBLIC, "SAGEBOX_PASSWORD_FILE": str(password_file)}, port=8765)
    return build_state(server=config, secret_key=KEY, database=tmp_data_dir / "server.db")


def client_for(state: AppState, *, url: str = PUBLIC) -> TestClient:
    from sagebox.app import create_app

    assert state.auth is not None
    config = load_config({"SAGEBOX_PUBLIC_URL": url}, port=8765)
    app = create_app(state, server=ServerAccess(config.hosts, config.origins, state.auth.sessions, config.https))
    return TestClient(app, base_url=url, follow_redirects=False)


@pytest.fixture
def client(state: AppState) -> TestClient:
    return client_for(state)


def sign_in(client: TestClient, password: str = PASSWORD) -> Any:
    return client.post("/api/auth/login", json={"password": password}, headers=ORIGIN)


@pytest.fixture
def signed_in(client: TestClient) -> TestClient:
    assert sign_in(client).status_code == 200
    return client


# nothing without a session -----------------------------------------------------------------------------------------------


def every_route(client: TestClient) -> tuple[list[tuple[str, str]], list[str]]:
    """The HTTP and WebSocket routes of the app, with any path parameter filled in, so a new route cannot be forgotten."""

    def walk(routes: list[Any]) -> list[Any]:
        found: list[Any] = []
        for route in routes:
            if isinstance(route, APIRoute | APIWebSocketRoute):
                found.append(route)
            inner = getattr(route, "original_router", None)
            if inner is not None:
                found += walk(inner.routes)
        return found

    routes = walk(client.app.routes)  # type: ignore[attr-defined]

    def filled(path: str) -> str:
        import re

        return re.sub(r"\{[^}]+\}", "x", path)

    http = [(method, filled(r.path)) for r in routes if isinstance(r, APIRoute) for method in r.methods]
    sockets = [filled(r.path) for r in routes if isinstance(r, APIWebSocketRoute)]
    return http, sockets


#: "/" is the page. It is a route of its own only when the UI is not built (as in the test jobs of CI), and public either way.
PUBLIC_ROUTES = {("GET", "/"), ("GET", "/api/health"), ("GET", "/api/auth/status"), ("POST", "/api/auth/login")}


def test_every_api_route_refuses_a_request_without_a_session(client: TestClient) -> None:
    http, sockets = every_route(client)
    assert len(http) > 40 and {"/ws/chat/x", "/ws/terminal/x"} <= set(sockets)  # the walk really found them
    for method, path in http:
        if (method, path) in PUBLIC_ROUTES:
            continue
        response = client.request(method, path, headers=ORIGIN)
        assert response.status_code == 401, f"{method} {path} answered {response.status_code}"


def test_every_websocket_refuses_a_handshake_without_a_session(client: TestClient) -> None:
    _, sockets = every_route(client)
    for path in sockets:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(path, headers={"Host": "sagebox.test", **ORIGIN}):
            pass


def test_the_token_of_the_local_mode_means_nothing_here(client: TestClient) -> None:
    assert client.get("/api/routers", headers={TOKEN_HEADER: "anything"}).status_code == 401
    assert client.get("/?t=anything").status_code != 302


def test_the_page_and_the_health_check_are_public(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"mode": "server", "authenticated": False}
    page = client.get("/")
    assert page.status_code == 200 and "<title>SageBox</title>" in page.text  # nothing else to see without signing in


def test_the_headers_of_a_server(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.headers["content-security-policy"] == SERVER_CSP
    assert "127.0.0.1" not in SERVER_CSP and "connect-src 'self';" in SERVER_CSP
    assert response.headers["strict-transport-security"].startswith("max-age=")
    assert response.headers["x-frame-options"] == "DENY"


def test_a_foreign_host_header_is_refused(client: TestClient) -> None:
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 421


# signing in and out ------------------------------------------------------------------------------------------------------


def test_signing_in_sets_a_locked_down_cookie(client: TestClient) -> None:
    response = sign_in(client)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert attribute.lower() in cookie.lower()
    assert client.get("/api/routers").status_code == 200
    assert client.get("/api/auth/status").json()["authenticated"] is True
    assert client.get("/api/session").json()["mode"] == "server"


def test_a_wrong_password_is_refused(client: TestClient) -> None:
    response = sign_in(client, "not the password")
    assert response.status_code == 401
    assert response.json()["code"] == "wrong_password"
    assert "set-cookie" not in response.headers


def test_signing_in_needs_an_allowed_origin(client: TestClient) -> None:
    for headers in ({}, {"Origin": "https://evil.example"}):
        response = client.post("/api/auth/login", json={"password": PASSWORD}, headers=headers)
        assert response.status_code == 403


def test_changes_with_a_session_need_an_allowed_origin(signed_in: TestClient) -> None:
    body = {"title": "x", "host": "192.0.2.50"}
    assert signed_in.post("/api/routers", json=body).status_code == 403
    assert signed_in.post("/api/routers", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert signed_in.post("/api/routers", json=body, headers=ORIGIN).status_code == 201


def test_signing_out_ends_the_session(signed_in: TestClient) -> None:
    token = signed_in.cookies[SESSION_COOKIE]
    assert signed_in.post("/api/auth/logout", headers=ORIGIN).status_code == 200
    signed_in.cookies.set(SESSION_COOKIE, token)  # a copy of the old cookie is no use either
    assert signed_in.get("/api/routers").status_code == 401


def test_an_open_websocket_stops_when_its_session_is_signed_out(signed_in: TestClient, state: AppState) -> None:
    chat = signed_in.post("/api/chats", json={}, headers=ORIGIN).json()["id"]
    headers = {"Host": "sagebox.test", **ORIGIN, "Cookie": f"{SESSION_COOKIE}={signed_in.cookies[SESSION_COOKIE]}"}
    with signed_in.websocket_connect(f"/ws/chat/{chat}", headers=headers) as socket:
        socket.send_text("not json")
        assert json.loads(socket.receive_text())["code"] == "bad_message"
        assert state.auth is not None
        state.auth.sessions.revoke(signed_in.cookies[SESSION_COOKIE])
        socket.send_text("not json")
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()
        assert closed.value.code == 1008


def test_too_many_attempts_are_refused_even_with_the_right_password(client: TestClient) -> None:
    for _ in range(5):
        assert sign_in(client, "wrong wrong wrong").status_code == 401
    response = sign_in(client)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_the_limiter_counts_per_address_and_in_total_and_forgets_after_a_while() -> None:
    now = [0.0]
    limiter = LoginLimiter(per_client=2, window=60, total=3, total_window=600, clock=lambda: now[0])
    assert limiter.attempt("a") == 0 and limiter.attempt("a") == 0
    assert limiter.attempt("a") > 0
    assert limiter.attempt("b") == 0
    assert limiter.attempt("c") > 0  # three in total
    now[0] = 601
    assert limiter.attempt("a") == 0
    limiter.succeeded("a")
    assert limiter.attempt("a") == 0 and limiter.attempt("a") == 0


def test_sessions_expire_when_idle_and_at_the_latest_after_their_lifetime() -> None:
    now = [0.0]
    sessions = Sessions(idle_seconds=10, max_seconds=25, clock=lambda: now[0])
    token = sessions.create()
    for at in (8, 16, 24):
        now[0] = at
        assert sessions.user(token) == "owner"
    now[0] = 26
    assert sessions.user(token) is None
    idle = sessions.create()
    now[0] = 37
    assert sessions.user(idle) is None


# the password ------------------------------------------------------------------------------------------------------------


def test_the_password_is_stored_as_a_salted_scrypt_hash() -> None:
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first.startswith("scrypt$32768$8$3$") and first != second
    assert verify_password(PASSWORD, first) and not verify_password(PASSWORD + "x", first)
    assert not verify_password(PASSWORD, "scrypt$broken") and not verify_password(PASSWORD, "md5$1$2$3$4$5")


def test_a_short_password_is_refused() -> None:
    with pytest.raises(ValueError, match="12 to"):
        hash_password("short")


def test_without_any_password_the_server_does_not_start(db: Database) -> None:
    with pytest.raises(NoPassword):
        Authenticator.create(db, None)
    PasswordStore(db).set(PASSWORD)
    assert Authenticator.create(db, None).password_hash()


async def test_a_saved_password_signs_in_and_a_changed_one_takes_over(db: Database) -> None:
    store = PasswordStore(db)
    store.set(PASSWORD)
    auth = Authenticator.create(db, None)
    assert await auth.check(PASSWORD)
    store.set("another long password")
    assert not await auth.check(PASSWORD) and await auth.check("another long password")


# configuration -----------------------------------------------------------------------------------------------------------


def test_plain_http_to_another_machine_is_refused() -> None:
    with pytest.raises(ConfigError, match="HTTPS"):
        load_config({"SAGEBOX_PUBLIC_URL": "http://192.168.1.5:8765"}, port=8765)


def test_the_default_is_loopback_with_the_port() -> None:
    config = load_config({}, port=8765)
    assert config.public_url == "http://localhost:8765" and not config.https
    assert {"localhost:8765", "127.0.0.1:8765", "[::1]:8765"} <= config.hosts
    assert "http://127.0.0.1:8765" in config.origins


def test_a_published_port_and_extra_hosts_are_accepted() -> None:
    config = load_config({"SAGEBOX_PUBLIC_URL": "http://localhost:9000", "SAGEBOX_ALLOWED_HOSTS": "sagebox.lan"}, port=8765)
    assert {"localhost:9000", "127.0.0.1:9000", "127.0.0.1:8765", "sagebox.lan"} <= config.hosts
    assert "http://localhost:9000" in config.origins and "https://sagebox.lan" in config.origins
    assert "http://sagebox.lan" not in config.origins


def test_the_default_port_of_https_may_be_left_out() -> None:
    config = load_config({"SAGEBOX_PUBLIC_URL": "https://sagebox.lan:443/"}, port=8765)
    assert config.public_url == "https://sagebox.lan" and {"sagebox.lan", "sagebox.lan:443"} <= config.hosts


@pytest.mark.parametrize("url", ["sagebox.lan", "ftp://sagebox.lan", "https://user@sagebox.lan", "https://sagebox.lan/app"])
def test_an_unusable_public_address_is_refused(url: str) -> None:
    with pytest.raises(ConfigError):
        load_config({"SAGEBOX_PUBLIC_URL": url}, port=8765)


def test_the_password_file_must_exist_and_be_long_enough(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config({"SAGEBOX_PASSWORD_FILE": str(tmp_path / "none")}, port=8765)
    (tmp_path / "short").write_text("abc\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="at least 12"):
        load_config({"SAGEBOX_PASSWORD_FILE": str(tmp_path / "short")}, port=8765)


def test_the_secret_key_comes_from_a_file_outside_the_data_or_from_the_environment(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    outside = tmp_path / "key"
    outside.write_text(KEY + "\n", encoding="utf-8")
    assert take_secret_key({"SAGEBOX_SECRET_KEY_FILE": str(outside)}, data_dir=data) == KEY
    environment = {"SAGEBOX_SECRET_KEY": KEY}
    assert take_secret_key(environment, data_dir=data) == KEY
    assert environment == {}  # no child process inherits it
    (data / "key").write_text(KEY, encoding="utf-8")
    with pytest.raises(ConfigError, match="inside the data folder"):
        take_secret_key({"SAGEBOX_SECRET_KEY_FILE": str(data / "key")}, data_dir=data)
    with pytest.raises(ConfigError, match="Server mode needs a key"):
        take_secret_key({}, data_dir=data)


# secrets on disk ---------------------------------------------------------------------------------------------------------


def on_disk(folder: Path) -> bytes:
    return b"".join(path.read_bytes() for path in folder.rglob("*") if path.is_file())


def test_no_secret_is_readable_on_disk(signed_in: TestClient, tmp_data_dir: Path) -> None:
    added = signed_in.post(
        "/api/routers", json={"title": "r1", "host": "192.0.2.60", "password": ROUTER_PASSWORD}, headers=ORIGIN
    )
    assert added.status_code == 201 and added.json()["has_password"] is True
    assert signed_in.put("/api/providers/openai", json={"api_key": API_KEY}, headers=ORIGIN).json()["has_key"] is True

    stored = on_disk(tmp_data_dir)
    for secret in (ROUTER_PASSWORD, API_KEY, PASSWORD, KEY):
        assert secret.encode() not in stored


def test_the_store_reads_back_what_it_saved_and_refuses_another_key(db: Database) -> None:
    store = EncryptedSecretStore(db, KEY)
    store.set("router:1", ROUTER_PASSWORD)
    assert store.get("router:1") == ROUTER_PASSWORD
    assert EncryptedSecretStore(db, KEY).get("router:1") == ROUTER_PASSWORD
    with pytest.raises(WrongSecretKey):
        EncryptedSecretStore(db, "another key, just as long as the first one!")
    store.delete("router:1")
    assert store.get("router:1") is None


def test_a_sealed_value_cannot_be_moved_to_another_name(db: Database) -> None:
    store = EncryptedSecretStore(db, KEY)
    store.set("router:1", ROUTER_PASSWORD)
    with sqlite3.connect(db.path) as conn:
        conn.execute("UPDATE server_secrets SET name = 'router:2' WHERE name = 'router:1'")
    with pytest.raises(WrongSecretKey):
        store.get("router:2")


def test_the_reserved_names_are_not_secrets_and_a_short_key_is_refused(db: Database) -> None:
    store = EncryptedSecretStore(db, KEY)
    for name in ("salt", "check"):
        with pytest.raises(ValueError):
            store.get(name)
        with pytest.raises(ValueError):
            store.delete(name)
    with pytest.raises(ValueError, match="at least 32"):
        EncryptedSecretStore(db, "too short")


# desktop things ----------------------------------------------------------------------------------------------------------


def test_the_claude_plan_is_not_available_and_says_why(signed_in: TestClient) -> None:
    providers = signed_in.get("/api/providers").json()["providers"]
    claude = next(p for p in providers if p["id"] == "claude-code")
    assert claude["available"] is False and claude["ready"] is False
    assert "not available on a SageBox server" in claude["problem"]
    assert all(p["available"] for p in providers if p["id"] != "claude-code")
    assert "not available" in signed_in.get("/api/agent/claude-code").json()["message"]
    assert signed_in.post("/api/agent/claude-code/login", headers=ORIGIN).status_code == 400
    assert signed_in.post("/api/agent/claude-code/update", headers=ORIGIN).status_code == 400
    models = signed_in.get("/api/providers/claude-code/models").json()
    assert models["models"] == [] and "not available" in models["message"]
    tried = signed_in.post("/api/providers/claude-code/test", headers=ORIGIN).json()
    assert tried["ok"] is False


def test_a_chat_on_the_claude_plan_is_refused(signed_in: TestClient) -> None:
    signed_in.put("/api/agent/provider", json={"provider": "claude-code"}, headers=ORIGIN)
    chat = signed_in.post("/api/chats", json={}, headers=ORIGIN).json()["id"]
    headers = {"Host": "sagebox.test", **ORIGIN, "Cookie": f"{SESSION_COOKIE}={signed_in.cookies[SESSION_COOKIE]}"}
    with signed_in.websocket_connect(f"/ws/chat/{chat}", headers=headers) as socket:
        socket.send_text(json.dumps({"type": "send", "text": "hello"}))
        frames = []
        while not frames or frames[-1]["type"] not in ("RUN_ERROR", "RUN_FINISHED"):
            frames.append(json.loads(socket.receive_text()))
    assert frames[-1]["code"] == "provider_not_ready"


def test_the_server_runs_without_qt() -> None:
    import subprocess
    import sys

    code = "import sys; import sagebox.server, sagebox.__main__, sagebox.state; print(sorted(m for m in sys.modules if 'PySide' in m))"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


# the real listener -------------------------------------------------------------------------------------------------------


def test_only_server_mode_listens_beyond_loopback() -> None:
    with pytest.raises(ValueError, match="server mode"):
        start_server(build_state(demo=True), host="0.0.0.0")


def test_a_server_starts_on_a_real_port_and_asks_for_the_password(state: AppState) -> None:
    import socket

    import httpx

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    running = start_server(state, host="127.0.0.1", port=port, server=load_config({}, port=port))
    try:
        base = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{base}/api/health").status_code == 200
        assert httpx.get(f"{base}/api/routers").status_code == 401
        signed_in = httpx.post(f"{base}/api/auth/login", json={"password": PASSWORD}, headers={"Origin": base})
        cookie = f"{SESSION_COOKIE}={signed_in.cookies[SESSION_COOKIE]}"
        assert httpx.get(f"{base}/api/routers", headers={"Cookie": cookie}).status_code == 200
    finally:
        running.stop()
