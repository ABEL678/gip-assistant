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
исправления»), а в теле — фактическое значение и объект: без них дефект
данных не чинится. Текст собирается **из полей исключения** (`value`,
`object_label`) и чистится `safe_stage_code` — `str(exc)` в тело не попадает
(инвариант модуля выше): значение из БД/конверта — это данные, и без чистки
оно могло бы переформатировать видимый текст ответа (bidi/RTL, управляющие
символы). Полный текст уходит только в лог (`logger.warning`, `%r` — repr
экранирует непечатаемые символы). `object_label` содержит идентификатор
объекта домена (`релиз-этап <uuid>`, `проект <uuid>`) — это не секрет и не
чужие данные: объект вызывающим и так адресуется, а без него дефект не найти.

Долг №2 добавляет вторую ветку того же рода — `UnknownEnumValueError`
(`enums.py:enum_from_db`): значение enum-колонки (`tasks.status`,
`cross_tasks.status`, `import_logs.status`) не из перечня. Раньше такое
значение доезжало до Pydantic-валидации схемы ответа и давало `500`;
теперь — `409` с `reason=unknown_enum_value` и безопасным текстом.
"""

from __future__ import annotations

import logging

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
from backend.src.domain.value_objects.enums import (
    UNKNOWN_ENUM_VALUE_REASON,
    UNKNOWN_STAGE_REASON,
    StageType,
    UnknownEnumValueError,
    UnknownStageError,
    safe_stage_code,
)

logger = logging.getLogger(__name__)

# Фиксированные безопасные тексты: без str(exc) и без токена.
_SPINE_DETAIL = "ошибка контура спайна"
_SPINE_AUTH_DETAIL = "ошибка аутентификации в спайне"
_SPINE_CONFLICT_DETAIL = "конфликт контура спайна"
_REGISTRY_CONFLICT_DETAIL = "конфликт реестра внешних идентификаторов"
_STAGE_CONFLICT_DETAIL = "стадия объекта не читается"
_ENUM_CONFLICT_DETAIL = "значение поля не читается"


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


def _unknown_stage_detail(exc: UnknownStageError) -> str:
    """Безопасный текст отказа: собран из полей, а не из `str(exc)`.

    Значение чистится (`safe_stage_code`: без управляющих и форматирующих
    символов, с обрезкой), метка объекта — тоже (в ней только имя категории и
    UUID, но правило одно на оба поля).
    """
    code = safe_stage_code(exc.value) or "?"
    label = safe_stage_code(exc.object_label, limit=80) or "объект не указан"
    allowed = ", ".join(stage.value for stage in StageType)
    return (
        f"стадия {code!r} ({label}) не входит в перечень {allowed}; "
        f"причина: {UNKNOWN_STAGE_REASON}"
    )


async def _unknown_stage(_: Request, exc: Exception) -> JSONResponse:
    """Неизвестная стадия в данных: 409, безопасный текст, полный — в лог.

    Обработчик срабатывает только потому, что `UnknownStageError` не
    наследует `ValueError` (`DomainDataError`): иначе его перехватывали
    широкие `except ValueError` роутов и `409` не наступал (аудит Г12, M1/S-2).

    Тело: `detail` — безопасный текст из полей; `reason` — машинночитаемая
    причина контракта §1.3 п. 1 (`unknown_stage`), чтобы сторона СОД и
    клиенты не разбирали текст регуляркой.
    """
    if not isinstance(exc, UnknownStageError):  # pragma: no cover - защита
        return JSONResponse(
            status_code=409, content={"detail": _STAGE_CONFLICT_DETAIL}
        )
    # Полный текст — только в лог; `%r` экранирует непечатаемые символы и
    # bidi-переопределения, поэтому подделать строку журнала значением нельзя.
    logger.warning(
        "дефект данных: неизвестная стадия %r (%s); допустимые значения: %s",
        exc.value,
        exc.object_label,
        ", ".join(stage.value for stage in StageType),
    )
    return JSONResponse(
        status_code=409,
        content={
            "detail": _unknown_stage_detail(exc),
            "reason": UNKNOWN_STAGE_REASON,
        },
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


async def _unknown_enum_value(_: Request, exc: Exception) -> JSONResponse:
    """Значение enum-колонки не из перечня: 409, безопасный текст (долг №2).

    Тот же порядок, что у `_unknown_stage`: дефект данных — не отказ схемы
    запроса и не сбой контура. Тело собирается из полей исключения (значение
    чистится общим санитайзером `safe_stage_code`: без управляющих и
    форматирующих символов, с обрезкой), `str(exc)` в тело не попадает;
    полный текст с `%r` уходит в лог.

    `field` в теле — имя колонки (`tasks.status`, …): без него дефект данных
    не находится, а секрета в имени колонки нет.
    """
    if not isinstance(exc, UnknownEnumValueError):  # pragma: no cover - защита
        # Конверт ровный: машинная причина есть и в fallback-ветке, иначе
        # клиент не отличит этот ответ от любого другого 409 (аудит, m-3).
        return JSONResponse(
            status_code=409,
            content={
                "detail": _ENUM_CONFLICT_DETAIL,
                "reason": UNKNOWN_ENUM_VALUE_REASON,
            },
        )
    value = safe_stage_code(exc.value) or "?"
    field = safe_stage_code(exc.field, limit=80) or "?"
    label = safe_stage_code(exc.object_label, limit=80) or "объект не указан"
    logger.warning(
        "дефект данных: значение %r в %s (%s) не входит в перечень %s",
        exc.value,
        exc.field,
        exc.object_label,
        exc.allowed,
    )
    return JSONResponse(
        status_code=409,
        content={
            "detail": (
                f"значение {value!r} колонки {field} ({label}) не входит "
                f"в перечень {exc.allowed}; причина: {UNKNOWN_ENUM_VALUE_REASON}"
            ),
            "reason": UNKNOWN_ENUM_VALUE_REASON,
        },
    )


def register_domain_exception_handlers(app: FastAPI) -> None:
    """Подключить маппинг доменных ошибок данных (не спайна).

    Отдельная функция, а не строка в `register_spine_exception_handlers`:
    там ошибки контура обмена, здесь — дефект собственных данных ГИП.
    """
    app.add_exception_handler(UnknownStageError, _unknown_stage)
    app.add_exception_handler(UnknownEnumValueError, _unknown_enum_value)
