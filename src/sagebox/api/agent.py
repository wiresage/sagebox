"""Provider settings, chats and the chat WebSocket. No route returns a key or a token."""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import replace
from typing import Any

import httpx
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from sagebox.agent import claude_code
from sagebox.agent.chat import ChatBusy, ChatNotFound
from sagebox.agent.config import check_base_url
from sagebox.agent.events import dump
from sagebox.agent.providers import PROVIDERS, ProviderNotReady, get_provider
from sagebox.agent.providers.base import ProviderInfo
from sagebox.agent.providers.models import list_models
from sagebox.agent.runtime import ServiceRefused
from sagebox.agent.service import AgentService
from sagebox.api.deps import State, problem
from sagebox.state import AppState

router = APIRouter()


class ProviderPatch(BaseModel):
    model: str | None = Field(default=None, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=4000, repr=False)
    effort: str | None = Field(default=None, max_length=20)


class ProviderTry(BaseModel):
    """What the person typed and has not saved yet. A test uses it instead of the saved values."""

    api_key: str | None = Field(default=None, max_length=4000, repr=False)
    base_url: str | None = Field(default=None, max_length=500)


class ActiveProvider(BaseModel):
    provider: str


class NewChat(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class Rewind(BaseModel):
    message_id: int
    #: True removes that message too (to edit it); False keeps it and cuts what came after.
    inclusive: bool = False


def agent_of(state: AppState) -> AgentService:
    if state.agent is None:
        raise RuntimeError("The agent is not set up in this app state.")
    return state.agent


# Providers --------------------------------------------------------------------------------------------------------------


@router.get("/api/providers")
def providers(state: State) -> dict[str, Any]:
    config = agent_of(state).config
    return {"active": config.active(), "providers": [config.status(provider_id) for provider_id in PROVIDERS]}


@router.put("/api/agent/provider", response_model=None)
def set_active_provider(body: ActiveProvider, state: State) -> Any:
    try:
        agent_of(state).config.set_active(body.provider)
    except KeyError as exc:
        return problem(404, "provider_not_found", exc.args[0])
    return {"active": body.provider}


@router.put("/api/providers/{provider_id}", response_model=None)
def update_provider(provider_id: str, patch: ProviderPatch, state: State) -> Any:
    config = agent_of(state).config
    try:
        if patch.api_key is not None:
            config.set_secret(provider_id, patch.api_key)
            state.redactor.add(patch.api_key.strip())
        config.save(provider_id, model=patch.model, base_url=patch.base_url, effort=patch.effort)
        return config.status(provider_id)
    except KeyError as exc:
        return problem(404, "provider_not_found", exc.args[0])
    except ValueError as exc:
        return problem(400, "invalid_provider_settings", str(exc))


@router.delete("/api/providers/{provider_id}/key", response_model=None)
def delete_provider_key(provider_id: str, state: State) -> Any:
    config = agent_of(state).config
    try:
        config.clear_secret(provider_id)
        return config.status(provider_id)
    except KeyError as exc:
        return problem(404, "provider_not_found", exc.args[0])


def _refusal_note(info: ProviderInfo, refused: ServiceRefused) -> str:
    """What the settings screen says when the service answered but refused: its status and words, then what to check."""
    detail = f": {refused.detail}" if refused.detail else ""
    if refused.status in (401, 403):
        return f"{info.label} refused the request (HTTP {refused.status}{detail}). {info.refusal_hint}".strip()
    if refused.status == 429:
        return f"{info.label} is limiting this account (HTTP 429). Wait a little and try again."
    return f"{info.label} answered HTTP {refused.status}{detail}."


async def _models(
    state: AppState, provider_id: str, try_key: str | None = None, try_url: str | None = None
) -> tuple[list[str], bool, str | None]:
    """Model ids a provider offers, whether the list came from the service, and a note when it did not. There is no built-in list.
    ``try_key`` and ``try_url`` are what the person typed and has not saved; they win over the saved values."""
    agent = agent_of(state)
    provider = get_provider(provider_id)
    if state.demo:
        return ["scripted"], False, "Demo mode: no provider is contacted."
    chosen = agent.config.settings(provider_id)
    secret = (try_key or "").strip() or agent.config.secret(provider_id)
    reason = agent.config.unavailable(provider_id)
    if reason:
        return [], False, reason
    try:
        if try_url and provider.info.needs_base_url:
            chosen = replace(chosen, base_url=check_base_url(try_url))
        if provider_id in ("copilot", "claude-code"):
            models = await agent.runtime.list_models(provider.session_provider(chosen, secret))
        else:
            provider.session_provider(
                replace(chosen, model=chosen.model or "x"), secret
            )  # a clear message when the key or address is missing
            models = await asyncio.to_thread(list_models, provider.info, chosen, secret)
    except (ProviderNotReady, ValueError) as exc:
        return [], False, str(exc)
    except ServiceRefused as exc:
        return [], False, _refusal_note(provider.info, exc)
    except httpx.HTTPStatusError as exc:
        return [], False, f"The server answered {exc.response.status_code}. Check the key and the address."
    except Exception as exc:
        return [], False, f"Could not reach the service ({type(exc).__name__})."
    return models, bool(models), None if models else "The service listed no models."


@router.get("/api/providers/{provider_id}/models", response_model=None)
async def provider_models(provider_id: str, state: State) -> Any:
    try:
        models, live, note = await _models(state, provider_id)
    except KeyError as exc:
        return problem(404, "provider_not_found", exc.args[0])
    details = None
    if provider_id == "claude-code" and live:
        details = await claude_code.models()  # cached: the call above just filled it
    return {"models": models, "live": live, "message": note, "details": details}


@router.post("/api/providers/{provider_id}/test", response_model=None)
async def test_provider(provider_id: str, state: State, body: ProviderTry | None = None) -> Any:
    """Try a key without saving it: list the models it can use. The models come back so the person can see what it unlocks."""
    if provider_id == "claude-code" and not state.demo and agent_of(state).config.unavailable(provider_id) is None:
        found = await claude_code.account()
        listed = (await _models(state, provider_id))[0] if found["signed_in"] else []
        return {"ok": found["signed_in"], "message": found["message"], "models": listed}
    try:
        models, live, note = await _models(state, provider_id, body.api_key if body else None, body.base_url if body else None)
    except KeyError as exc:
        return problem(404, "provider_not_found", exc.args[0])
    if live:
        return {"ok": True, "message": f"Connected. {len(models)} models available.", "models": models}
    return {"ok": False, "message": note or "The service returned no models.", "models": []}


def _no_claude_code(state: AppState) -> str | None:
    """Why Claude Code must not be run here, or None when it may."""
    if state.demo:
        return "Demo mode: Claude Code is not contacted."
    return agent_of(state).config.unavailable("claude-code")


@router.get("/api/agent/claude-code")
async def claude_account(state: State) -> dict[str, Any]:
    reason = _no_claude_code(state)
    if reason:
        return {"installed": False, "signed_in": False, "plan": None, "message": reason}
    return {**await claude_code.account(), "version": await claude_code.version()}


@router.post("/api/agent/claude-code/update", response_model=None)
async def claude_update(state: State) -> Any:
    reason = _no_claude_code(state)
    if reason:
        return problem(400, "claude_code_unavailable", reason)
    ok, message = await claude_code.update()
    return {"ok": ok, "message": message, "version": await claude_code.version()}


@router.post("/api/agent/claude-code/login", status_code=202, response_model=None)
async def claude_login(state: State) -> Any:
    reason = _no_claude_code(state)
    if reason:
        return problem(400, "claude_code_unavailable", reason)
    try:
        await claude_code.start_login()
    except OSError as exc:
        return problem(400, "claude_code_unavailable", str(exc))
    return {"started": True}


# Chats ------------------------------------------------------------------------------------------------------------------


@router.get("/api/chats")
def list_chats(state: State) -> list[dict[str, Any]]:
    return agent_of(state).chats.summaries()


@router.post("/api/chats", status_code=201)
def create_chat(body: NewChat, state: State) -> dict[str, Any]:
    return agent_of(state).chats.create(body.title)


@router.get("/api/chats/{chat_id}")
def get_chat(chat_id: str, state: State) -> dict[str, Any]:
    return agent_of(state).chats.get(chat_id)


@router.post("/api/chats/{chat_id}/rewind")
async def rewind_chat(chat_id: str, body: Rewind, state: State) -> dict[str, Any]:
    chats = agent_of(state).chats
    cut = chats.rewind(chat_id, body.message_id, inclusive=body.inclusive)
    await chats.forget(
        chat_id
    )  # the runtime's saved session still holds the removed messages; the next run starts from the stored ones
    return cut


@router.delete("/api/chats/{chat_id}", status_code=204)
async def delete_chat(chat_id: str, state: State) -> None:
    chats = agent_of(state).chats
    await chats.cancel(chat_id)
    chats.delete(chat_id)
    await chats.forget(chat_id)


@router.websocket("/ws/chat/{chat_id}")
async def chat_socket(websocket: WebSocket, chat_id: str) -> None:
    """Client frames: ``{"type": "send", "text": "...", "router_id": "..."}`` and ``{"type": "cancel"}``.
    Server frames are AG-UI events as JSON text, from RUN_STARTED to RUN_FINISHED or RUN_ERROR."""
    state: AppState = websocket.app.state.sagebox
    chats = agent_of(state).chats
    await websocket.accept()

    async def reject(code: str, message: str) -> None:
        await websocket.send_text(json.dumps({"type": "RUN_ERROR", "code": code, "message": message}))

    async def stream(text: str, router_id: str | None) -> None:
        try:
            async for event in chats.run(chat_id, text, router_id):
                await websocket.send_text(dump(event))
        except ChatNotFound as exc:
            await reject("chat_not_found", str(exc))
        except ChatBusy as exc:
            await reject("chat_busy", str(exc))

    run: asyncio.Task[None] | None = None
    try:
        while True:
            try:
                message = json.loads(await websocket.receive_text())
            except json.JSONDecodeError:
                await reject("bad_message", "Frames must be JSON.")
                continue
            kind = message.get("type") if isinstance(message, dict) else None
            if kind == "send" and isinstance(message.get("text"), str):
                if run is not None and not run.done():
                    await reject("chat_busy", "The assistant is still answering in this chat.")
                    continue
                router_id = message.get("router_id")
                run = asyncio.create_task(stream(message["text"], router_id if isinstance(router_id, str) else None))
            elif kind == "cancel":
                await chats.cancel(chat_id)
            else:
                await reject("bad_message", "Unknown frame.")
    except WebSocketDisconnect:
        pass
    finally:
        if run is not None and not run.done():
            await chats.cancel(chat_id)
            run.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await run
