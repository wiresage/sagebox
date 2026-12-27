"""Search, settings, neighbors and the terminal WebSocket, through the API in demo mode."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from sagebox.app import create_app
from sagebox.db import Database
from sagebox.search import LiveIndex, SchemaIndex, search_views
from sagebox.security import TOKEN_HEADER
from sagebox.settings import Settings, SettingsStore
from sagebox.state import build_state

TOKEN = "t0ken-for-tests"
PORT = 8765


@pytest.fixture
def client() -> TestClient:
    app = create_app(build_state(demo=True), token=TOKEN, port=PORT)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN})


def a_router(client: TestClient) -> str:
    return str(client.get("/api/routers").json()[0]["id"])


# schema index ---------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def schema_index() -> SchemaIndex:
    return SchemaIndex()


def test_the_schema_index_covers_the_command_database(schema_index: SchemaIndex) -> None:
    assert len(schema_index) > 5000
    assert schema_index.version.startswith("7.")


def test_menu_and_parameter_search(schema_index: SchemaIndex) -> None:
    top = schema_index.search("firewall filter")
    assert top
    assert top[0].kind in ("menu", "command")
    assert "/ip/firewall/filter" in top[0].title or "/ipv6/firewall/filter" in top[0].title
    params = schema_index.search("dhcp lease time")
    assert any(h.kind == "parameter" and "lease-time" in h.title for h in params)
    assert schema_index.search("") == []
    assert schema_index.search("zzzzqqqq") == []


def test_every_word_must_match(schema_index: SchemaIndex) -> None:
    assert schema_index.search("firewall filter qqqqzzzz") == []


# views and live rows --------------------------------------------------------------------------------------------------


def test_view_search_needs_a_router_for_tables() -> None:
    assert [h.title for h in search_views("firewall", None)] == []
    titles = [h.title for h in search_views("firewall", "r1")]
    assert titles[:2] == ["Firewall filter", "Firewall NAT"] or "Firewall filter" in titles
    assert search_views("dash", "r1")[0].title == "Dashboard"
    assert search_views("rout", None)[0].title == "Routers"


def test_live_index_finds_rows() -> None:
    live = LiveIndex()
    live.update("r1", "ip-addresses", [{"address": "192.168.88.1/24", "interface": "bridge-lan", "comment": "LAN gateway"}])
    live.update("r1", "interfaces", [{"name": "ether1", "type": "ether", "comment": "WAN"}])
    assert live.has("r1") and not live.has("r2")
    hits = live.search("r1", "gateway")
    assert [h.title for h in hits] == ["192.168.88.1/24"]
    assert hits[0].target == {"type": "table", "name": "ip-addresses"}
    assert [h.title for h in live.search("r1", "wan")] == ["ether1"]
    assert live.search("r2", "wan") == []
    live.forget("r1")
    assert not live.has("r1")


# API ------------------------------------------------------------------------------------------------------------------


def test_search_api_combines_views_rows_and_menus(client: TestClient) -> None:
    rid = a_router(client)
    body = client.get("/api/search", params={"q": "ether", "router": rid}).json()
    kinds = {r["kind"] for r in body["results"]}
    assert {"row", "menu"} <= kinds or {"row", "command"} <= kinds
    rows = [r for r in body["results"] if r["kind"] == "row"]
    assert any(r["title"] == "ether1" for r in rows)

    views = client.get("/api/search", params={"q": "dhcp lea", "router": rid}).json()["results"]
    assert views[0]["kind"] == "view" and views[0]["title"] == "DHCP leases"
    assert views[0]["target"] == {"type": "table", "name": "dhcp-leases"}

    assert client.get("/api/search", params={"q": "  "}).json() == {"results": []}
    unknown = client.get("/api/search", params={"q": "ether", "router": "nope"}).json()["results"]
    assert not [r for r in unknown if r["kind"] == "row"]


def test_settings_defaults_update_and_validation(client: TestClient) -> None:
    assert client.get("/api/settings").json() == {"theme": "system", "safe_mode_seconds": 120, "strict_script_check": False}
    updated = client.put("/api/settings", json={"theme": "dark", "safe_mode_seconds": 300}).json()
    assert updated["theme"] == "dark" and updated["safe_mode_seconds"] == 300
    assert client.get("/api/settings").json()["theme"] == "dark"  # persisted
    bad = client.put("/api/settings", json={"safe_mode_seconds": 5})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_setting"
    assert client.put("/api/settings", json={"theme": "purple"}).status_code == 422
    assert client.get("/api/settings").json()["safe_mode_seconds"] == 300


def test_settings_store_survives_corruption(db: Database) -> None:
    store = SettingsStore(db)
    assert store.get() == Settings()
    with db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('theme', 'not json')")
        conn.execute("INSERT INTO settings (key, value) VALUES ('unknown_key', '1')")
    assert store.get() == Settings()
    store.update({"strict_script_check": True, "unknown_key": 1})
    assert store.get().strict_script_check is True


def test_neighbors_in_demo_mode(client: TestClient) -> None:
    body = client.get("/api/neighbors").json()
    assert body["listening"] is True and body["error"] is None
    assert [n["identity"] for n in body["neighbors"]] == ["core-switch", "new-router", "office-ap"]
    assert body["neighbors"][1]["address"] == "192.168.88.250"
    assert client.post("/api/neighbors/refresh").json()["listening"] is True


def test_the_terminal_websocket_bridges_the_console(client: TestClient) -> None:
    rid = a_router(client)
    headers = {"Host": f"127.0.0.1:{PORT}", TOKEN_HEADER: TOKEN}
    with client.websocket_connect(f"/ws/terminal/{rid}?cols=100&rows=30", headers=headers) as ws:
        banner = b""
        while b"> " not in banner:
            banner += ws.receive_bytes()
        assert b"MikroTik RouterOS" in banner
        ws.send_bytes(b"hi\r")
        ws.send_text(json.dumps({"type": "resize", "cols": 80, "rows": 24}))
        out = b""
        while b"demo router" not in out:
            out += ws.receive_bytes()
        assert b"hi" in out


def test_the_terminal_reports_an_unknown_router(client: TestClient) -> None:
    headers = {"Host": f"127.0.0.1:{PORT}", TOKEN_HEADER: TOKEN}
    with client.websocket_connect("/ws/terminal/does-not-exist", headers=headers) as ws:
        message = json.loads(ws.receive_text())
        assert message["type"] == "error"


def test_a_search_hit_reads_values_as_a_person_would() -> None:
    live = LiveIndex()
    live.update("r1", "logs", [{"time": "2026-12-27 08:00:00", "topics": ["system", "info"], "message": "user admin logged in"}])
    [hit] = live.search("r1", "logged")
    assert "Topics: system, info" in hit.subtitle and "[" not in hit.subtitle
