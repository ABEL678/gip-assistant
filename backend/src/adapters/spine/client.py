"""Адаптер спайна (СОД) на httpx — шаг 5.2.

Только транспорт: не пишет БД и журнал (журнал — `SpineCallService`).
Никаких прямых HTTP-вызовов СОД мимо `SpinePort` (МАСТЕР-СПЕКА §0.3 п. 1).
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable

import httpx

from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpinePort,
    SpineRequest,
    SpineResponse,
)
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
)

logger = logging.getLogger(__name__)

#: Ожидаемые scope'ы токена по контрактам спайна (предпроверка до сети).
#: Финальные значения по SPINE_CONTRACTS_K1_K5 ред. 2.7: сводка путей и
#: схем — §4 (`backlog:sync` — К1 вниз, `release-stage:sync` — К2; оба
#: входящие write-scope'ы СОД, В12 от 12.12.2026), `project:assign` — К6,
#: согласован пакетом С14 (§3.7). Предпроверка не тратит сетевой вызов на
#: гарантированный 403 (аудит Г11, S7).
CONTRACT_SCOPES: dict[SpineContract, str] = {
    SpineContract.K1: "backlog:sync",
    SpineContract.K2: "release-stage:sync",
    SpineContract.K6: "project:assign",
}

_MAX_ERROR_LEN = 500
_MAX_BODY_CHARS = 2000

#: Предел краткой причины в тексте ошибки: тело ответа СОД (HTML-страница
#: прокси, длинный JSON) не должно съедать журнал и диагностику.
_MAX_REASON_CHARS = 200


class SpineClient(SpinePort):
    """HTTP-клиент СОД: Bearer, scopes-префлайт, ретраи с лимитом."""

    def __init__(
        self,
        *,
        base_url: str,
        api_token: str,
        scopes: set[str] | None = None,
        enabled: bool = True,
        timeout_seconds: float = 10.0,
        max_attempts: int = 3,
        backoff_base_seconds: float = 0.5,
        backoff_factor: float = 2.0,
        backoff_max_seconds: float = 8.0,
        backoff_jitter: float = 0.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        monotonic: Callable[[], float] | None = None,
        rng: Callable[[], float] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_token = api_token
        self._scopes = scopes
        self._enabled = enabled
        self._timeout = timeout_seconds
        self._max_attempts = max(1, max_attempts)
        self._backoff_base = backoff_base_seconds
        self._backoff_factor = backoff_factor
        self._backoff_max = backoff_max_seconds
        self._backoff_jitter = max(0.0, min(float(backoff_jitter), 0.9))
        self._transport = transport
        self._sleep = sleep or asyncio.sleep
        self._monotonic = monotonic or time.monotonic
        self._rng = rng or random.random

    def _sanitize(self, text: str) -> str:
        """Убрать токен из текста ошибки и обрезать длину."""
        if self._api_token:
            text = text.replace(self._api_token, "***")
        return text[:_MAX_ERROR_LEN]

    @classmethod
    def _brief_reason(cls, response: httpx.Response) -> str:
        """Краткая причина из тела ответа: `error`/`detail`, иначе текст.

        Пустое тело — не повод отдавать пустую строку (живой прогон:
        `SpineUnavailableError("HTTP 503: ")`, причина потеряна). Порядок
        источников: поле конверта ошибок §2.2 (`error`, `detail`, `message`),
        затем тело как текст, затем `reason_phrase` протокола, и только потом
        явное «пустой ответ».
        """
        text = response.text or ""
        parsed = cls._parse_body(text)
        brief = text
        if isinstance(parsed, dict) and "raw" not in parsed:
            for key in ("error", "detail", "message"):
                value = parsed.get(key)
                if isinstance(value, str) and value.strip():
                    brief = value
                    break
        brief = " ".join(brief.split())[:_MAX_REASON_CHARS]
        return (
            brief
            or (response.reason_phrase or "").strip()
            or "пустой ответ"
        )

    def _http_error(
        self, status_code: int, url: str, response: httpx.Response
    ) -> str:
        """Текст ошибки HTTP: код, статус, URL и краткая причина (§2.2).

        Токена в тексте нет (он не входит ни в URL, ни в `reason_phrase`), а
        `_sanitize` страхует случай, когда СОД эхом вернул присланный заголовок.
        """
        reason = (response.reason_phrase or "").strip()
        head = f"HTTP {status_code} {reason}".rstrip()
        return self._sanitize(
            f"{head} {url}: {self._brief_reason(response)}"
        )

    def _scope_preflight(self, contract: SpineContract) -> str | None:
        """Вернуть причину пропуска, если scope отсутствует (пусто = off)."""
        if self._scopes is None:
            return None
        required = CONTRACT_SCOPES.get(contract)
        if required is None:
            return None
        if required not in self._scopes:
            return f"scope required: {required}"
        return None

    def _backoff(self, attempt_index: int) -> float:
        """Задержка ретрая: base·factor^n, jitter (±j доля), не выше max.

        Инвариант плана 5.3 §6.1: jitter применяется к уже ограниченной базе,
        после чего итоговая задержка повторно ограничивается `backoff_max` —
        задержка никогда не превышает `SPINE_BACKOFF_MAX_SECONDS`
        (даже при `rng → 1.0`).
        """
        delay = min(
            self._backoff_base * (self._backoff_factor**attempt_index),
            self._backoff_max,
        )
        if self._backoff_jitter:
            noise = (self._rng() * 2.0 - 1.0) * self._backoff_jitter
            delay = delay * (1.0 + noise)
        return max(0.0, min(delay, self._backoff_max))

    async def send(self, request: SpineRequest) -> SpineResponse:
        if not self._enabled:
            return self._skipped("spine disabled")
        if not self._api_token:
            return self._skipped("api token not configured")
        scope_reason = self._scope_preflight(request.contract)
        if scope_reason is not None:
            return self._skipped(scope_reason)

        headers = {
            "Authorization": f"Bearer {self._api_token}",
            "Content-Type": "application/json",
            "Idempotency-Key": request.call_key,
            "X-Request-Id": request.request_id,
        }
        url = f"{self._base_url}{request.path}"
        attempts: list[SpineAttempt] = []
        last_error: str | None = None
        last_http: int | None = None
        last_body: dict | None = None
        last_status = SpineCallStatus.FAILED

        for attempt_index in range(self._max_attempts):
            if attempt_index:
                await self._sleep(self._backoff(attempt_index - 1))
            started = self._monotonic()
            try:
                async with httpx.AsyncClient(
                    transport=self._transport,
                    timeout=self._timeout,
                ) as client:
                    response = await client.request(
                        request.method,
                        url,
                        json=request.payload,
                        params=request.query or None,
                        headers=headers,
                    )
            except httpx.TimeoutException as err:
                duration = int((self._monotonic() - started) * 1000)
                last_status = SpineCallStatus.TIMEOUT
                last_error = self._sanitize(f"timeout: {err}")
                attempts.append(
                    SpineAttempt(
                        status=SpineCallStatus.TIMEOUT,
                        http_status=None,
                        duration_ms=duration,
                        error=last_error,
                    )
                )
                continue
            except httpx.HTTPError as err:
                duration = int((self._monotonic() - started) * 1000)
                last_status = SpineCallStatus.FAILED
                last_error = self._sanitize(f"transport: {err}")
                attempts.append(
                    SpineAttempt(
                        status=SpineCallStatus.FAILED,
                        http_status=None,
                        duration_ms=duration,
                        error=last_error,
                    )
                )
                continue

            duration = int((self._monotonic() - started) * 1000)
            status_code = response.status_code
            last_http = status_code
            body = self._parse_body(response.text)

            if 200 <= status_code < 300:
                attempts.append(
                    SpineAttempt(
                        status=SpineCallStatus.OK,
                        http_status=status_code,
                        duration_ms=duration,
                    )
                )
                return SpineResponse(
                    final_status=SpineCallStatus.OK,
                    http_status=status_code,
                    body=body,
                    error=None,
                    attempts=attempts,
                )

            last_error = self._http_error(status_code, url, response)
            # Тело ошибки сохраняется, а не выбрасывается: конверт §2.2 несёт
            # `code` и `details.reason`, по которым различаются ответы одного
            # HTTP-кода (оба вида `409` Г11, `reason_required` в `422`).
            # Без тела эти ответы неотличимы (аудит Г11, M1).
            last_body = body
            retryable = status_code == 429 or status_code >= 500
            attempts.append(
                SpineAttempt(
                    status=SpineCallStatus.FAILED,
                    http_status=status_code,
                    duration_ms=duration,
                    error=last_error,
                )
            )
            last_status = SpineCallStatus.FAILED
            if not retryable:
                break

        return SpineResponse(
            final_status=last_status,
            http_status=last_http,
            body=last_body,
            error=last_error or "spine call failed",
            attempts=attempts,
        )

    @staticmethod
    def _parse_body(text: str) -> dict | None:
        if not text:
            return None
        try:
            import json

            parsed = json.loads(text)
        except ValueError:
            return {"raw": text[:_MAX_BODY_CHARS]}
        return parsed if isinstance(parsed, dict) else {"raw": text[:_MAX_BODY_CHARS]}

    @staticmethod
    def _skipped(reason: str) -> SpineResponse:
        return SpineResponse(
            final_status=SpineCallStatus.SKIPPED,
            http_status=None,
            body=None,
            error=None,
            attempts=[
                SpineAttempt(
                    status=SpineCallStatus.SKIPPED,
                    http_status=None,
                    duration_ms=0,
                    skipped_reason=reason,
                )
            ],
        )
