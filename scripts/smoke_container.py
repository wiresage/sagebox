"""Start a SageBox compose stack with throw-away secrets, check the sign-in and what it protects, and remove it again.

    python3 scripts/smoke_container.py -f docker-compose.yml -f my-override.yml
    python3 scripts/smoke_container.py -f oci://ghcr.io/wiresage/sagebox-compose:feat-web-app

The arguments go to ``docker compose``. Only the standard library is used, so it runs on a bare CI runner.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT = "sagebox-smoke"
PORT = int(os.environ.get("SMOKE_PORT", "8765"))
ORIGIN = f"http://localhost:{PORT}"


def compose(arguments: list[str], *command: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", "-p", PROJECT, *arguments, *command], check=True, capture_output=capture, text=True
    )
    return result.stdout if capture else ""


def request(method: str, path: str, *, headers: dict[str, str] | None = None, body: Any = None) -> tuple[int, Any, str]:
    connection = http.client.HTTPConnection("localhost", PORT, timeout=30)
    try:
        sent = dict(headers or {})
        if body is not None:
            sent["Content-Type"] = "application/json"
        connection.request(method, path, body=None if body is None else json.dumps(body), headers=sent)
        response = connection.getresponse()
        text = response.read().decode(errors="replace")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = text
        return response.status, data, response.headers.get("Set-Cookie", "")
    finally:
        connection.close()


def expect(what: str, condition: object) -> None:
    print(("ok   " if condition else "FAIL ") + what, flush=True)
    if not condition:
        raise SystemExit(1)


def check(password: str) -> None:
    expect("health answers", request("GET", "/api/health")[0] == 200)
    expect("the page is served", "<title>SageBox</title>" in request("GET", "/")[1])
    expect("the API refuses without a session", request("GET", "/api/routers")[0] == 401)
    upgrade = {
        "Connection": "Upgrade",
        "Upgrade": "websocket",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": base64.b64encode(secrets.token_bytes(16)).decode(),
        "Origin": ORIGIN,
    }
    expect("a WebSocket is refused without a session", request("GET", "/ws/chat/x", headers=upgrade)[0] == 403)
    origin = {"Origin": ORIGIN}
    status = request("POST", "/api/auth/login", headers=origin, body={"password": "wrong wrong wrong"})[0]
    expect("a wrong password is refused", status == 401)
    status, _, cookie = request("POST", "/api/auth/login", headers=origin, body={"password": password})
    expect("the password signs in", status == 200)
    attributes = cookie.lower()
    expect("the cookie is locked down", all(a in attributes for a in ("httponly", "secure", "samesite=strict")))
    signed = {"Cookie": cookie.split(";")[0]}
    expect("server mode", request("GET", "/api/session", headers=signed)[1]["mode"] == "server")
    providers = request("GET", "/api/providers", headers=signed)[1]["providers"]
    expect("the Claude plan is not offered", [p["id"] for p in providers if not p["available"]] == ["claude-code"])
    parts = {p["name"]: p for p in request("GET", "/api/components", headers=signed)[1]}
    expect("the RouterOS skills are inside", parts["routeros-skills"]["version"])
    status = request(
        "POST", "/api/routers", headers={**signed, **origin}, body={"title": "r", "host": "192.0.2.1", "password": "x" * 12}
    )[0]
    expect("a router password can be saved", status == 201)


def main() -> None:
    arguments = sys.argv[1:]
    if not arguments:
        raise SystemExit(__doc__)
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        password = secrets.token_urlsafe(18)
        for name, value in (("password", password), ("key", secrets.token_urlsafe(32))):
            (directory / name).write_text(value + "\n", encoding="utf-8")
            (directory / name).chmod(0o644)  # the container's user must be able to read them
        os.environ.update(SAGEBOX_SECRETS_DIR=folder, SAGEBOX_PORT=str(PORT))
        try:
            compose(arguments, "up", "-d", "-y", "--wait", "--wait-timeout", "120")
            check(password)
            uid = compose(arguments, "exec", "-T", "sagebox", "id", "-u", capture=True).strip()
            expect("runs as an ordinary user", uid == "10001")
        except BaseException:
            subprocess.run(["docker", "compose", "-p", PROJECT, *arguments, "logs", "--no-color", "--tail", "60"], check=False)
            raise
        finally:
            subprocess.run(["docker", "compose", "-p", PROJECT, *arguments, "down", "-v"], check=False)


if __name__ == "__main__":
    main()
