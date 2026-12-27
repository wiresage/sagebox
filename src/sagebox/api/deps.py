"""Shared dependencies and the error mapping of the API."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from sagebox.agent.chat import ChatBusy, ChatNotFound
from sagebox.agent.instructions import PromptNotFound, PromptRefused
from sagebox.changes import ChangeError, ChangeNotFound
from sagebox.inventory import DuplicateTitle, RouterNotFound
from sagebox.routeros.errors import (
    AuthenticationFailed,
    CommandFailed,
    HostKeyMismatch,
    HostKeyUnknown,
    RouterConnectionError,
    RouterOSError,
    UnsupportedRouterOS,
)
from sagebox.routeros.views import UnknownView
from sagebox.secrets import KeychainUnavailable
from sagebox.state import AppState


def get_state(request: Request) -> AppState:
    state: AppState = request.app.state.sagebox
    return state


State = Annotated[AppState, Depends(get_state)]


def problem(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse({"code": code, "message": message, **extra}, status_code=status)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RouterNotFound)
    async def _not_found(_: Request, exc: RouterNotFound) -> JSONResponse:
        return problem(404, "router_not_found", str(exc))

    @app.exception_handler(DuplicateTitle)
    async def _duplicate(_: Request, exc: DuplicateTitle) -> JSONResponse:
        return problem(409, "duplicate_title", str(exc))

    @app.exception_handler(ChangeNotFound)
    async def _change_not_found(_: Request, exc: ChangeNotFound) -> JSONResponse:
        return problem(404, "change_not_found", str(exc))

    @app.exception_handler(ChangeError)
    async def _change_error(_: Request, exc: ChangeError) -> JSONResponse:
        status = 400 if exc.code == "confirmation_required" else 409
        return problem(status, exc.code, exc.message)

    @app.exception_handler(ChatNotFound)
    async def _chat_not_found(_: Request, exc: ChatNotFound) -> JSONResponse:
        return problem(404, "chat_not_found", str(exc))

    @app.exception_handler(ChatBusy)
    async def _chat_busy(_: Request, exc: ChatBusy) -> JSONResponse:
        return problem(409, "chat_busy", str(exc))

    @app.exception_handler(PromptNotFound)
    async def _prompt_not_found(_: Request, exc: PromptNotFound) -> JSONResponse:
        return problem(404, "prompt_not_found", str(exc))

    @app.exception_handler(PromptRefused)
    async def _prompt_refused(_: Request, exc: PromptRefused) -> JSONResponse:
        return problem(422, "prompt_refused", str(exc))

    @app.exception_handler(UnknownView)
    async def _unknown_view(_: Request, exc: UnknownView) -> JSONResponse:
        return problem(404, "view_not_found", str(exc))

    @app.exception_handler(KeychainUnavailable)
    async def _keychain(_: Request, exc: KeychainUnavailable) -> JSONResponse:
        return problem(503, "keychain_unavailable", str(exc))

    @app.exception_handler(HostKeyUnknown)
    async def _unknown_key(_: Request, exc: HostKeyUnknown) -> JSONResponse:
        return problem(409, "host_key_unknown", str(exc), fingerprint=exc.fingerprint, key_type=exc.key_type)

    @app.exception_handler(HostKeyMismatch)
    async def _key_mismatch(_: Request, exc: HostKeyMismatch) -> JSONResponse:
        return problem(409, "host_key_mismatch", str(exc), expected=exc.expected, actual=exc.actual)

    @app.exception_handler(AuthenticationFailed)
    async def _auth(_: Request, exc: AuthenticationFailed) -> JSONResponse:
        return problem(403, "router_auth_failed", str(exc), log=list(exc.log))

    @app.exception_handler(RouterConnectionError)
    async def _unreachable(_: Request, exc: RouterConnectionError) -> JSONResponse:
        return problem(502, "router_unreachable", str(exc), log=list(exc.log))

    @app.exception_handler(UnsupportedRouterOS)
    async def _unsupported(_: Request, exc: UnsupportedRouterOS) -> JSONResponse:
        return problem(422, "router_unsupported", str(exc), log=list(exc.log))

    @app.exception_handler(CommandFailed)
    async def _command_failed(_: Request, exc: CommandFailed) -> JSONResponse:
        return problem(422, "router_command_failed", exc.message, log=list(exc.log))

    @app.exception_handler(RouterOSError)
    async def _other(_: Request, exc: RouterOSError) -> JSONResponse:
        return problem(502, "router_error", str(exc), log=list(exc.log))

    @app.exception_handler(ValueError)
    async def _value(_: Request, exc: ValueError) -> JSONResponse:
        return problem(422, "invalid_value", str(exc))
