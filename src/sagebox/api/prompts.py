"""The owner's prompts. SageBox's own instructions are listed read only; no route can change them."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from sagebox.agent.instructions import Kind, PromptService
from sagebox.agent.prompt import locked_sections
from sagebox.api.agent import agent_of
from sagebox.api.deps import State

router = APIRouter()


class NewPrompt(BaseModel):
    kind: Kind
    title: str
    body: str


class PromptPatch(BaseModel):
    title: str | None = None
    body: str | None = None
    enabled: bool | None = None


class Order(BaseModel):
    kind: Kind
    ids: list[str]


def _prompts(state: State) -> PromptService:
    return agent_of(state).prompts


@router.get("/api/prompts")
def list_prompts(state: State) -> dict[str, Any]:
    return {"locked": locked_sections(), "prompts": _prompts(state).every()}


@router.post("/api/prompts", status_code=201)
def add_prompt(body: NewPrompt, state: State) -> dict[str, Any]:
    return _prompts(state).add(body.kind, body.title, body.body)


@router.put("/api/prompts/order", status_code=204)
def order_prompts(body: Order, state: State) -> None:
    _prompts(state).reorder(body.kind, body.ids)


@router.patch("/api/prompts/{prompt_id}")
def update_prompt(prompt_id: str, patch: PromptPatch, state: State) -> dict[str, Any]:
    return _prompts(state).update(prompt_id, title=patch.title, body=patch.body, enabled=patch.enabled)


@router.post("/api/prompts/{prompt_id}/reset")
def reset_prompt(prompt_id: str, state: State) -> dict[str, Any]:
    return _prompts(state).reset(prompt_id)


@router.delete("/api/prompts/{prompt_id}", status_code=204)
def delete_prompt(prompt_id: str, state: State) -> None:
    _prompts(state).delete(prompt_id)
