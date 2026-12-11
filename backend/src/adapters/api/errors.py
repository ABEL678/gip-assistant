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

Отдельно от спайна — `UnknownStageError` (контракт ред. 2.3, §1.3): неизвестная
стадия в строке БД. Это не ошибка транспорта и не отказ схемы запроса, а
расхождение данных: строку нельзя прочитать как стадию. Поэтому 409
`state_conflict` (та же логика, что у §5.2.1: «данные разошлись, повтори после
исправления»), а в `detail` — фактическое значение и объект: без них дефект
данных не чинится. Токенов и внутренних UUID в тексте нет — `object_label`
содержит только идентификатор объекта домена (`релиз-этап <uuid>`), он и так
адресуется вызывающим.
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
from backend.src.domain.value_objects.enums import UnknownStageError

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


async def _unknown_stage(_: Request, exc: Exception) -> JSONResponse:
    """Неизвестная стадия в данных: 409 и текст с фактическим значением.

    `str(exc)` здесь безопасен: это доменный текст с кодом стадии и
    идентификатором объекта, секретов в нём нет (§1.3 контракта требует
    назвать фактическое значение, иначе дефект данных не диагностируется).
    """
    return JSONResponse(status_code=409, content={"detail": str(exc)})


def register_spine_exception_handlers(app: FastAPI) -> None:
    """Подключить маппинг ошибок спайна/реестра к приложению."""
    app.add_exception_handler(SpinePayloadConflictError, _conflict)
    app.add_exception_handler(ExternalIdLinkConflictError, _registry_conflict)
    app.add_exception_handler(SpinePayloadRejectedError, _rejected)
    app.add_exception_handler(SpineScopeError, _forbidden)
    app.add_exception_handler(SpineAuthError, _bad_gateway)
    app.add_exception_handler(SpineUnavailableError, _queued)
    app.add_exception_handler(SpineError, _spine_generic)


def register_domain_exception_handlers(app: FastAPI) -> None:
    """Подключить маппинг доменных ошибок данных (не спайна).

    Отдельная функция, а не строка в `register_spine_exception_handlers`:
    там ошибки контура обмена, здесь — дефект собственных данных ГИП.
    """
    app.add_exception_handler(UnknownStageError, _unknown_stage)
