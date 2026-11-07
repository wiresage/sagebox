"""The router API against the demo state (fake routers) and, for the connect flow, an in-process SSH server."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sagebox.app import create_app
from sagebox.routeros.api import RouterAPI
from sagebox.routeros.fake import FakeRouter
from sagebox.security import TOKEN_HEADER
from sagebox.state import AppState, build_state
from support.ssh_server import FakeSSHServer

TOKEN = "t0ken-for-tests"
PORT = 8765


def make_client(state: AppState) -> TestClient:
    app = create_app(state, token=TOKEN, port=PORT)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN})


@pytest.fixture
def demo() -> TestClient:
    return make_client(build_state(demo=True))


def router_id(client: TestClient, title: str = "demo-edge") -> str:
    return next(r["id"] for r in client.get("/api/routers").json() if r["title"] == title)


def test_session(demo: TestClient) -> None:
    body = demo.get("/api/session").json()
    assert body["demo"] is True
    assert body["keychain"] is True
    assert body["version"]


def test_demo_routers_are_listed_without_secrets(demo: TestClient) -> None:
    routers = demo.get("/api/routers").json()
    assert {r["title"] for r in routers} == {"demo-edge", "demo-branch"}
    assert all(r["has_password"] is True and "password" not in r for r in routers)
    assert all(r["connected"] is False for r in routers)


def test_create_update_delete(demo: TestClient) -> None:
    created = demo.post("/api/routers", json={"title": "Lab", "host": "192.0.2.77", "password": "pw", "tags": ["lab"]})
    assert created.status_code == 201
    body = created.json()
    assert "password" not in body and body["has_password"] is True
    rid = body["id"]

    assert demo.post("/api/routers", json={"title": "lab", "host": "192.0.2.78"}).json()["code"] == "duplicate_title"
    assert demo.patch(f"/api/routers/{rid}", json={"title": "Lab 2", "password": ""}).json()["has_password"] is False
    assert demo.get(f"/api/routers/{rid}").json()["title"] == "Lab 2"
    assert demo.delete(f"/api/routers/{rid}").status_code == 204
    assert demo.get(f"/api/routers/{rid}").status_code == 404
    assert demo.get(f"/api/routers/{rid}").json()["code"] == "router_not_found"


def test_invalid_input_is_rejected_without_echoing_the_password(demo: TestClient) -> None:
    response = demo.post("/api/routers", json={"title": "x", "host": "bad host", "password": "never-print-me"})
    assert response.status_code == 422
    assert "never-print-me" not in response.text


def test_connect_dashboard_and_disconnect(demo: TestClient) -> None:
    rid = router_id(demo)
    connected = demo.post(f"/api/routers/{rid}/connect").json()
    assert connected["connected"] is True
    assert connected["info"]["identity"] == "demo-edge"
    assert demo.get("/api/routers").json()[0]["connected"] in (True, False)
    dash = demo.get(f"/api/routers/{rid}/dashboard").json()
    assert dash["info"]["version"] == "7.25 (stable)"
    assert 0 <= dash["info"]["memory_used_percent"] <= 100
    assert demo.post(f"/api/routers/{rid}/disconnect").status_code == 204


def test_table_specs_and_rows(demo: TestClient) -> None:
    specs = demo.get("/api/tables").json()
    assert [s["name"] for s in specs] == [
        "interfaces",
        "ip-addresses",
        "routes",
        "firewall-filter",
        "firewall-nat",
        "dhcp-leases",
        "logs",
    ]
    rid = router_id(demo)
    for spec in specs:
        body = demo.get(f"/api/routers/{rid}/tables/{spec['name']}").json()
        assert body["total"] > 0 and body["rows"], spec["name"]
        assert body["spec"]["name"] == spec["name"]
    missing = demo.get(f"/api/routers/{rid}/tables/nope")
    assert (missing.status_code, missing.json()["code"]) == (404, "view_not_found")


def test_menu_browser_validates_paths_and_masks_secrets() -> None:
    fake = FakeRouter("lab")
    fake.tables["/ppp/secret"] = [{".id": "*1", "name": "u1", "password": "hunter2", "service": "pptp"}]
    client = make_client(build_state(demo=True, factory=lambda router, password: fake))
    rid = router_id(client)
    body = client.get(f"/api/routers/{rid}/menu", params={"path": "/ppp/secret"}).json()
    assert body["columns"] == [".id", "name", "password", "service"]
    assert body["rows"][0]["password"] == "***"
    assert body["rows"][0]["name"] == "u1"
    assert client.get(f"/api/routers/{rid}/menu", params={"path": "/ip address; /system reboot"}).status_code == 422
    unknown = client.get(f"/api/routers/{rid}/menu", params={"path": "/no/such/menu"})
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "router_command_failed"


def test_traffic_samples(demo: TestClient) -> None:
    rid = router_id(demo)
    body = demo.get(f"/api/routers/{rid}/traffic", params={"interfaces": "ether1,ether2"}).json()
    assert set(body["samples"]) == {"ether1", "ether2"}
    assert "rx-bits-per-second" in body["samples"]["ether1"]


@pytest.fixture
def ssh_client() -> Iterator[tuple[TestClient, FakeSSHServer]]:
    server = FakeSSHServer()

    def handler(command: str) -> str:
        if "/system/resource" in command:
            return json.dumps(
                {
                    "version": "7.25 (stable)",
                    "board-name": "CHR",
                    "architecture-name": "x86_64",
                    "uptime": "2h",
                    "cpu-load": 5,
                    "cpu-count": 2,
                    "total-memory": 1000,
                    "free-memory": 400,
                    "total-hdd-space": 10,
                    "free-hdd-space": 5,
                }
            )
        if "/system/identity" in command:
            return json.dumps({"name": "lab-ssh"})
        return "bad command name"

    server.handler = handler
    yield make_client(build_state(demo=False, database=None)), server
    server.stop()


def add_ssh_router(client: TestClient, server: FakeSSHServer, password: str = "secret") -> str:
    created = client.post(
        "/api/routers",
        json={"title": "ssh lab", "host": server.host, "port": server.port, "username": "admin", "password": password},
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def test_connecting_asks_for_the_host_key_then_works(ssh_client: tuple[TestClient, FakeSSHServer]) -> None:
    client, server = ssh_client
    rid = add_ssh_router(client, server)

    first = client.post(f"/api/routers/{rid}/connect")
    assert first.status_code == 409
    assert first.json()["code"] == "host_key_unknown"
    assert first.json()["fingerprint"] == server.fingerprint
    assert server.commands == []  # no credential and no command was sent to the unverified key

    wrong = client.post(f"/api/routers/{rid}/trust", json={"fingerprint": "SHA256:" + "x" * 43})
    assert wrong.status_code == 409
    assert wrong.json()["code"] == "host_key_mismatch"

    trusted = client.post(f"/api/routers/{rid}/trust", json={"fingerprint": server.fingerprint})
    assert trusted.status_code == 200
    assert trusted.json()["host_key_fingerprint"] == server.fingerprint

    connected = client.post(f"/api/routers/{rid}/connect")
    assert connected.status_code == 200, connected.text
    assert connected.json()["info"]["identity"] == "lab-ssh"
    assert client.get(f"/api/routers/{rid}/dashboard").json()["info"]["cpu_load"] == 5


def test_a_changed_host_key_blocks_the_connection(ssh_client: tuple[TestClient, FakeSSHServer]) -> None:
    client, server = ssh_client
    rid = add_ssh_router(client, server)
    client.post(f"/api/routers/{rid}/trust", json={"fingerprint": server.fingerprint})
    assert client.post(f"/api/routers/{rid}/connect").status_code == 200
    client.post(f"/api/routers/{rid}/disconnect")
    server.rotate_host_key()
    blocked = client.post(f"/api/routers/{rid}/connect")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "host_key_mismatch"


def test_a_wrong_router_password_is_reported(ssh_client: tuple[TestClient, FakeSSHServer]) -> None:
    client, server = ssh_client
    rid = add_ssh_router(client, server, password="wrong")
    client.post(f"/api/routers/{rid}/trust", json={"fingerprint": server.fingerprint})
    response = client.post(f"/api/routers/{rid}/connect")
    assert response.status_code == 403
    assert response.json()["code"] == "router_auth_failed"
    log = " | ".join(response.json()["log"])  # the steps of the attempt, for the person to read
    assert "SSH banner" in log and "Logging in as admin" in log and "rejected the user name or password" in log
    assert "wrong" not in log  # never the password


def test_a_router_without_serialize_is_refused_with_a_reason(ssh_client: tuple[TestClient, FakeSSHServer]) -> None:
    client, server = ssh_client
    server.handler = lambda command: "bad command name serialize (line 1 column 7)"
    rid = add_ssh_router(client, server)
    client.post(f"/api/routers/{rid}/trust", json={"fingerprint": server.fingerprint})
    response = client.post(f"/api/routers/{rid}/connect")
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "router_unsupported"
    assert ":serialize" in body["message"] and "update the router" in body["message"]


def test_an_unreachable_router_is_reported() -> None:
    client = make_client(build_state(demo=False))
    created = client.post("/api/routers", json={"title": "gone", "host": "127.0.0.1", "port": 1})
    rid = created.json()["id"]
    response = client.post(f"/api/routers/{rid}/connect")
    assert response.status_code == 502
    assert response.json()["code"] == "router_unreachable"


def test_changing_the_address_forgets_the_trusted_key(ssh_client: tuple[TestClient, FakeSSHServer]) -> None:
    client, server = ssh_client
    rid = add_ssh_router(client, server)
    client.post(f"/api/routers/{rid}/trust", json={"fingerprint": server.fingerprint})
    updated: dict[str, Any] = client.patch(f"/api/routers/{rid}", json={"host": "127.0.0.1", "port": server.port}).json()
    assert updated["host_key_fingerprint"] == server.fingerprint  # same address, same pin
    other = FakeSSHServer()
    try:
        moved: dict[str, Any] = client.patch(f"/api/routers/{rid}", json={"port": other.port}).json()
        assert moved["host_key_fingerprint"] is None
    finally:
        other.stop()


def test_the_connection_is_a_router_api(demo: TestClient) -> None:
    state: AppState = demo.app.state.sagebox  # type: ignore[attr-defined]
    api: RouterAPI = state.connections.get(router_id(demo))
    assert api.info().identity == "demo-edge"
