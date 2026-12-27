"""Signing in and out of a SageBox server. ``sagebox serve`` without ``--host`` uses the launch token instead."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from sagebox.api.deps import State, problem
from sagebox.auth import MAX_PASSWORD_CHARS
from sagebox.security import SESSION_COOKIE

log = logging.getLogger(__name__)

router = APIRouter()


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_CHARS, repr=False)


@router.get("/api/auth/status")
def status(request: Request, state: State) -> dict[str, Any]:
    """Public: the page asks this first, to know whether to show the sign-in form."""
    if state.auth is None:
        return {"mode": "local", "authenticated": True}
    signed_in = state.auth.sessions.user(request.cookies.get(SESSION_COOKIE, "")) is not None
    return {"mode": "server", "authenticated": signed_in}


@router.post("/api/auth/login", response_model=None)
async def login(body: Login, request: Request, state: State) -> Any:
    auth = state.auth
    if auth is None:
        return problem(404, "no_login", "This SageBox has no sign-in. Open it from the address it printed.")
    client = request.client.host if request.client else "unknown"
    wait = auth.limiter.attempt(client)
    if wait:
        refused = problem(429, "too_many_attempts", f"Too many attempts. Try again in {wait} seconds.", retry_after=wait)
        refused.headers["Retry-After"] = str(wait)
        return refused
    if not await auth.check(body.password):
        log.warning("failed sign-in from %s", client)
        return problem(401, "wrong_password", "That password is not right.")
    auth.limiter.succeeded(client)
    state.redactor.add(body.password)  # so it is masked if it ever turns up in a chat
    auth.sessions.revoke(request.cookies.get(SESSION_COOKIE, ""))
    response = JSONResponse({"authenticated": True})
    response.set_cookie(SESSION_COOKIE, auth.sessions.create(), path="/", secure=True, httponly=True, samesite="strict")
    return response


@router.post("/api/auth/logout", response_model=None)
def logout(request: Request, state: State) -> Any:
    if state.auth is not None:
        state.auth.sessions.revoke(request.cookies.get(SESSION_COOKIE, ""))
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response
