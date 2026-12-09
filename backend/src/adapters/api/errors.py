"""Единый маппинг доменных ошибок спайна в HTTP-коды (шаг 5.2, аудит).

Регистрируется в `main.py` и в тестовых приложениях:
`SpinePayloadConflictError`/`ExternalIdLinkConflictError` → 409,
`SpinePayloadRejectedError` → 400, `SpineScopeError` → 403,
`SpineAuthError` → 502, `SpineUnavailableError` → 202 (`queued`).
Токен в тело ответа не попадает: текст ошибки уже маскирован клиентом и
обрезается до 500 символов.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.src.domain.entities.external_id_link import (
    ExternalIdLinkConflictError,
)
from backend.src.domain.ports.spine_port import (
    SpineAuthError,
    SpineError,
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
    SpineScopeError,
    SpineUnavailableError,
)

_MAX_DETAIL = 500


def _detail(exc: Exception) -> str:
    return (str(exc) or type(exc).__name__)[:_MAX_DETAIL]


async def _conflict(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": _detail(exc)})


async def _rejected(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": _detail(exc)})


async def _forbidden(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": _detail(exc)})


async def _bad_gateway(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": _detail(exc)})


async def _queued(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=202,
        content={"status": "queued", "detail": _detail(exc)},
    )


def register_spine_exception_handlers(app: FastAPI) -> None:
    """Подключить маппинг ошибок спайна/реестра к приложению."""
    app.add_exception_handler(SpinePayloadConflictError, _conflict)
    app.add_exception_handler(ExternalIdLinkConflictError, _conflict)
    app.add_exception_handler(SpinePayloadRejectedError, _rejected)
    app.add_exception_handler(SpineScopeError, _forbidden)
    app.add_exception_handler(SpineAuthError, _bad_gateway)
    app.add_exception_handler(SpineUnavailableError, _queued)
    app.add_exception_handler(SpineError, _bad_gateway)
