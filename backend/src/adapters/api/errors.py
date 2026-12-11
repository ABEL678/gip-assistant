"""Единый маппинг доменных ошибок спайна в HTTP-коды (5.2, аудит 5.3).

Регистрируется в `main.py` и в тестовых приложениях:
`SpinePayloadConflictError`/`ExternalIdLinkConflictError` → 409,
`SpinePayloadRejectedError` → 400, `SpineScopeError` → 403,
`SpineAuthError` → 502, `SpineUnavailableError` → 202 (`queued`).
`SpineNotFoundError` (404 от СОД, §2.3) отдельного обработчика не имеет:
pull К0 разбирает его в домене и отдаёт исходом `not_found`, а для остальных
контуров он попадает в нейтральный `SpineError` → 502.

Инвариант §6.2 плана 5.3: текст исключения в тело ответа **не попадает** —
`detail` фиксирован для каждого обработчика. Диагностический текст (уже
маскированный клиентом спайна) пишется только в `spine_call_log`/логи.
Причина: у подклассов `SpineAuthError`/`SpineScopeError`/… свои обработчики,
поэтому фикс базового `SpineError` инвариант «не светить токен» не закрывает.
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

# Фиксированные безопасные тексты: без str(exc) и без токена.
_SPINE_DETAIL = "ошибка контура спайна"
_SPINE_AUTH_DETAIL = "ошибка аутентификации в спайне"
_SPINE_CONFLICT_DETAIL = "конфликт контура спайна"
_REGISTRY_CONFLICT_DETAIL = "конфликт реестра внешних идентификаторов"


async def _conflict(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": _SPINE_CONFLICT_DETAIL})


async def _registry_conflict(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=409, content={"detail": _REGISTRY_CONFLICT_DETAIL}
    )


async def _rejected(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": _SPINE_DETAIL})


async def _forbidden(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": _SPINE_DETAIL})


async def _bad_gateway(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": _SPINE_AUTH_DETAIL})


async def _spine_generic(_: Request, exc: Exception) -> JSONResponse:
    """Базовый `SpineError`/неизвестный сбой контура: нейтральный detail."""
    return JSONResponse(status_code=502, content={"detail": _SPINE_DETAIL})


async def _queued(_: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=202,
        content={"status": "queued", "detail": _SPINE_DETAIL},
    )


def register_spine_exception_handlers(app: FastAPI) -> None:
    """Подключить маппинг ошибок спайна/реестра к приложению."""
    app.add_exception_handler(SpinePayloadConflictError, _conflict)
    app.add_exception_handler(ExternalIdLinkConflictError, _registry_conflict)
    app.add_exception_handler(SpinePayloadRejectedError, _rejected)
    app.add_exception_handler(SpineScopeError, _forbidden)
    app.add_exception_handler(SpineAuthError, _bad_gateway)
    app.add_exception_handler(SpineUnavailableError, _queued)
    app.add_exception_handler(SpineError, _spine_generic)
