"""Provider settings, chats and the chat WebSocket through the HTTP API, in demo mode (scripted runtime, in-memory keychain)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sagebox.agent.providers import SessionProvider
from sagebox.agent.runtime import ScriptedRuntime, ServiceRefused, echo_script
from sagebox.agent.service import build_agent_service
from sagebox.app import create_app
from sagebox.security import COOKIE_NAME, TOKEN_HEADER
from sagebox.state import AppState, build_state

TOKEN = "t0ken-for-tests"
PORT = 8765
WS_HEADERS = {"Host": f"127.0.0.1:{PORT}", TOKEN_HEADER: TOKEN}


@pytest.fixture
def state() -> AppState:
    state = build_state(demo=True)
    # A runtime of its own keeps the provider checks on; the plain demo assistant needs no provider (see the last test).
    state.agent = build_agent_service(state, runtime=ScriptedRuntime(echo_script))
    return state


@pytest.fixture
def client(state: AppState) -> TestClient:
    app = create_app(state, token=TOKEN, port=PORT)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN})


def ready(client: TestClient) -> None:
    client.put("/api/providers/openai", json={"api_key": "sk-test"})
    client.put("/api/agent/provider", json={"provider": "openai"})


def conversation(ws: Any, text: str, **extra: Any) -> list[dict[str, Any]]:
    ws.send_text(json.dumps({"type": "send", "text": text, **extra}))
    frames: list[dict[str, Any]] = []
    while True:
        frame = json.loads(ws.receive_text())
        frames.append(frame)
        if frame["type"] in ("RUN_FINISHED", "RUN_ERROR"):
            return frames


# providers --------------------------------------------------------------------------------------------------------------


def test_the_providers_are_listed_with_what_each_needs(client: TestClient) -> None:
    body = client.get("/api/providers").json()
    assert body["active"] == "copilot"
    assert [p["id"] for p in body["providers"]] == ["copilot", "openai", "anthropic", "claude-code", "compatible"]
    copilot = body["providers"][0]
    assert copilot["auth"] == "github_token" and copilot["ready"] is False and "GitHub token" in copilot["problem"]
    assert body["providers"][4]["needs_base_url"] is True


def test_a_key_is_stored_in_the_keychain_and_never_returned(client: TestClient, state: AppState) -> None:
    response = client.put("/api/providers/openai", json={"api_key": "sk-abc123", "model": "gpt-5-mini"})
    assert response.status_code == 200
    assert response.json()["has_key"] is True and response.json()["ready"] is True and response.json()["model"] == "gpt-5-mini"
    assert "sk-abc123" not in response.text and "sk-abc123" not in client.get("/api/providers").text
    assert state.secrets.get("provider:openai") == "sk-abc123"
    assert "sk-abc123" in state.redactor.secrets
    removed = client.delete("/api/providers/openai/key")
    assert removed.json()["has_key"] is False and state.secrets.get("provider:openai") is None


def test_bad_provider_requests_are_answered_with_a_reason(client: TestClient) -> None:
    assert client.put("/api/providers/nope", json={}).status_code == 404
    assert client.put("/api/agent/provider", json={"provider": "nope"}).status_code == 404
    assert client.delete("/api/providers/nope/key").status_code == 404
    bad = client.put("/api/providers/compatible", json={"base_url": "https://user:pw@host/v1"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_provider_settings"
    assert client.put("/api/providers/openai", json={"api_key": "   "}).status_code == 400
    assert client.put("/api/agent/provider", json={"provider": "anthropic"}).json() == {"active": "anthropic"}
    assert client.get("/api/providers").json()["active"] == "anthropic"


class RefusingRuntime(ScriptedRuntime):
    async def list_models(self, provider: SessionProvider) -> list[str]:
        raise ServiceRefused(403, "unauthorized: not authorized to use this Copilot feature")


def test_a_refused_token_is_explained_on_the_settings_screen(state: AppState) -> None:
    state.agent = build_agent_service(state, runtime=RefusingRuntime(echo_script))
    state.demo = False  # the model list is not faked outside demo mode
    client = TestClient(
        create_app(state, token=TOKEN, port=PORT), base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN}
    )
    client.put("/api/providers/copilot", json={"api_key": "github_pat_test"})
    models = client.get("/api/providers/copilot/models").json()
    assert models["live"] is False and "HTTP 403" in models["message"] and "Copilot plan" in models["message"]
    assert "not authorized to use this Copilot feature" in models["message"]
    test = client.post("/api/providers/copilot/test").json()
    assert test["ok"] is False and "refused the request" in test["message"]
    assert "github_pat_test" not in json.dumps([models, test])


class ListingRuntime(ScriptedRuntime):
    def __init__(self) -> None:
        super().__init__(echo_script)
        self.tokens: list[str | None] = []

    async def list_models(self, provider: SessionProvider) -> list[str]:
        self.tokens.append(provider.github_token)
        return ["model-b", "model-a"]


def live_client(state: AppState) -> TestClient:
    state.demo = False  # the model list is not faked outside demo mode
    return TestClient(
        create_app(state, token=TOKEN, port=PORT), base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN}
    )


def test_a_key_can_be_tested_before_it_is_saved_and_lists_what_it_can_use(state: AppState) -> None:
    runtime = ListingRuntime()
    state.agent = build_agent_service(state, runtime=runtime)
    client = live_client(state)
    typed = client.post("/api/providers/copilot/test", json={"api_key": "github_pat_typed"}).json()
    assert typed == {"ok": True, "message": "Connected. 2 models available.", "models": ["model-b", "model-a"]}
    assert runtime.tokens == ["github_pat_typed"]
    assert state.secrets.get("provider:copilot") is None  # testing saved nothing
    assert client.get("/api/providers").json()["providers"][0]["has_key"] is False


def test_without_a_key_there_is_no_model_list_and_no_built_in_one(state: AppState) -> None:
    state.agent = build_agent_service(state, runtime=ListingRuntime())
    client = live_client(state)
    for provider in ("copilot", "openai", "anthropic"):
        body = client.get(f"/api/providers/{provider}/models").json()
        assert body["models"] == [] and body["live"] is False and "Add" in body["message"], provider
    assert "suggested_models" not in client.get("/api/providers").json()["providers"][1]
    test = client.post("/api/providers/openai/test", json={}).json()
    assert test["ok"] is False and test["models"] == []
    bad = client.post("/api/providers/compatible/test", json={"base_url": "https://user:pw@host/v1"}).json()
    assert bad["ok"] is False and "user name" in bad["message"]


def test_the_demo_has_one_scripted_model_and_unknown_providers_are_404(client: TestClient) -> None:
    body = client.get("/api/providers/openai/models").json()
    assert body["models"] == ["scripted"] and body["live"] is False and "Demo mode" in body["message"]
    assert client.get("/api/providers/nope/models").status_code == 404
    assert client.post("/api/providers/nope/test").status_code == 404


def test_the_effort_is_kept_per_provider_and_checked(client: TestClient) -> None:
    assert client.put("/api/providers/openai", json={"effort": "high"}).json()["effort"] == "high"
    assert client.get("/api/providers").json()["providers"][1]["effort"] == "high"
    assert client.put("/api/providers/openai", json={"effort": ""}).json()["effort"] == ""  # back to the model's own
    assert client.put("/api/providers/openai", json={"effort": "ludicrous"}).status_code == 400


# chats ------------------------------------------------------------------------------------------------------------------


def test_chats_can_be_created_listed_read_and_deleted(client: TestClient) -> None:
    created = client.post("/api/chats", json={"title": "Firewall review"})
    assert created.status_code == 201
    chat_id = created.json()["id"]
    assert [c["title"] for c in client.get("/api/chats").json()] == ["Firewall review"]
    assert client.get(f"/api/chats/{chat_id}").json()["messages"] == []
    assert client.delete(f"/api/chats/{chat_id}").status_code == 204
    missing = client.get(f"/api/chats/{chat_id}")
    assert missing.status_code == 404 and missing.json()["code"] == "chat_not_found"
    assert client.delete(f"/api/chats/{chat_id}").status_code == 404


def test_a_conversation_over_the_websocket(client: TestClient) -> None:
    ready(client)
    chat_id = client.post("/api/chats", json={}).json()["id"]
    router = client.get("/api/routers").json()[0]
    with client.websocket_connect(f"/ws/chat/{chat_id}", headers=WS_HEADERS) as ws:
        frames = conversation(ws, "Which routers do I have?", router_id=router["id"])
    types = [f["type"] for f in frames]
    assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED"
    assert "TOOL_CALL_START" in types and "TEXT_MESSAGE_CONTENT" in types
    stored = client.get(f"/api/chats/{chat_id}").json()
    assert [m["role"] for m in stored["messages"]][:2] == ["user", "assistant"]
    assert stored["title"] == "Which routers do I have?"


def test_a_chat_can_be_rewound_to_an_earlier_message(client: TestClient) -> None:
    ready(client)
    chat_id = client.post("/api/chats", json={}).json()["id"]
    with client.websocket_connect(f"/ws/chat/{chat_id}", headers=WS_HEADERS) as ws:
        conversation(ws, "first question")
        conversation(ws, "second question")
    stored = client.get(f"/api/chats/{chat_id}").json()["messages"]
    users = [m for m in stored if m["role"] == "user"]
    assert [m["content"] for m in users] == ["first question", "second question"]

    kept = client.post(f"/api/chats/{chat_id}/rewind", json={"message_id": users[0]["id"]}).json()
    assert kept["messages"] and kept["messages"][0]["content"] == "first question"
    assert not any(m["content"] == "second question" for m in kept["messages"])  # everything after the message is gone

    cut = client.post(f"/api/chats/{chat_id}/rewind", json={"message_id": users[0]["id"], "inclusive": True}).json()
    assert cut["messages"] == []  # editing the first message removes it as well
    assert client.post("/api/chats/nope/rewind", json={"message_id": 1}).status_code == 404


def test_the_websocket_without_a_provider_reports_what_to_do(client: TestClient) -> None:
    chat_id = client.post("/api/chats", json={}).json()["id"]
    with client.websocket_connect(f"/ws/chat/{chat_id}", headers=WS_HEADERS) as ws:
        frames = conversation(ws, "hi")
    assert frames[-1]["type"] == "RUN_ERROR" and frames[-1]["code"] == "provider_not_ready"


def test_the_websocket_rejects_bad_frames_and_unknown_chats(client: TestClient) -> None:
    chat_id = client.post("/api/chats", json={}).json()["id"]
    with client.websocket_connect(f"/ws/chat/{chat_id}", headers=WS_HEADERS) as ws:
        ws.send_text("not json")
        assert json.loads(ws.receive_text())["code"] == "bad_message"
        ws.send_text(json.dumps({"type": "dance"}))
        assert json.loads(ws.receive_text())["code"] == "bad_message"
        ws.send_text(json.dumps({"type": "send", "text": 5}))
        assert json.loads(ws.receive_text())["code"] == "bad_message"
        ws.send_text(json.dumps({"type": "cancel"}))  # nothing running: accepted without a reply
    with client.websocket_connect("/ws/chat/nope", headers=WS_HEADERS) as ws:
        ws.send_text(json.dumps({"type": "send", "text": "hi"}))
        assert json.loads(ws.receive_text())["code"] == "chat_not_found"


def test_the_chat_websocket_needs_the_token(client: TestClient) -> None:
    chat_id = client.post("/api/chats", json={}).json()["id"]
    plain = TestClient(client.app, base_url=f"http://127.0.0.1:{PORT}")
    with pytest.raises(WebSocketDisconnect), plain.websocket_connect(f"/ws/chat/{chat_id}", headers={"Host": WS_HEADERS["Host"]}):
        pass
    cookie = {"Host": WS_HEADERS["Host"], "Cookie": f"{COOKIE_NAME}={TOKEN}", "Origin": "https://evil.example"}
    with pytest.raises(WebSocketDisconnect), plain.websocket_connect(f"/ws/chat/{chat_id}", headers=cookie):
        pass  # the right cookie from a foreign page


def test_the_demo_assistant_needs_no_provider() -> None:
    app = create_app(build_state(demo=True), token=TOKEN, port=PORT)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", headers={TOKEN_HEADER: TOKEN})
    chat_id = client.post("/api/chats", json={}).json()["id"]
    with client.websocket_connect(f"/ws/chat/{chat_id}", headers=WS_HEADERS) as ws:
        frames = conversation(ws, "hello")
    assert frames[-1]["type"] == "RUN_FINISHED"
    assert any(f["type"] == "TOOL_CALL_RESULT" and "demo-edge" in f["content"] for f in frames)
