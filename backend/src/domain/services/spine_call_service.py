"""SpineCallService — журналирование вызовов спайна (шаг 5.2).

Журнал ведётся в домене (не в адаптере): адаптер не имеет `AsyncSession`
и не открывает собственные транзакции. Каждая попытка = строка
`spine_call_log`; пропуски без сети (`all unchanged`, `frame unchanged`,
pull off) пишутся через `record_skipped`.
"""

from __future__ import annotations

import uuid

from backend.src.domain.entities.spine_call_log import SpineCallLog
from backend.src.domain.ports.repositories import SpineCallLogRepository
from backend.src.domain.ports.spine_port import (
    SpineAttempt,
    SpineAuthError,
    SpineNotFoundError,
    SpinePayloadConflictError,
    SpinePayloadRejectedError,
    SpinePort,
    SpineRequest,
    SpineResponse,
    SpineScopeError,
    SpineUnavailableError,
)
from backend.src.domain.value_objects.enums import (
    SpineCallStatus,
    SpineContract,
    SpineDirection,
)


class SpineCallService:
    """Единая точка вызова СОД: вызов → журнал → доменная ошибка."""

    def __init__(
        self,
        *,
        port: SpinePort,
        log_repo: SpineCallLogRepository,
    ) -> None:
        self._port = port
        self._log_repo = log_repo

    async def execute(self, request: SpineRequest) -> SpineResponse:
        response = await self._port.send(request)
        await self._log_attempts(request, response)
        self._raise_for_status(response)
        return response

    async def record_skipped(
        self,
        *,
        contract: SpineContract,
        external_ids: list[str],
        payload_version: str | None,
        request_id: str | None = None,
        reason: str = "skipped",
    ) -> SpineCallLog:
        """Записать пропуск без сети (журнал на каждый логический вызов)."""
        return await self._log_repo.save(
            SpineCallLog(
                contract=contract,
                direction=SpineDirection.TO_SOD,
                status=SpineCallStatus.SKIPPED,
                external_ids=list(external_ids),
                duration_ms=0,
                error=reason,
                payload_version=payload_version,
                request_id=request_id or uuid.uuid4().hex,
            )
        )

    async def record_inbound(
        self,
        *,
        contract: SpineContract,
        external_ids: list[str],
        payload_version: str | None,
        status: SpineCallStatus,
        error: str | None = None,
        request_id: str | None = None,
        http_status: int | None = None,
        response_body: dict | None = None,
    ) -> SpineCallLog:
        """Записать результат применения pull (ровно одна строка на вызов).

        `direction=from_sod`: HTTP-попытки исходящего запроса пишет `execute`,
        эта строка — факт применения/отказа (шаг 5.3 §2.2 п. 11).

        `response_body` передаётся только для отказа, который человек обязан
        разобрать по исходному ответу (§5.8.1 п. 4): по журналу видно, что
        именно прислал СОД, а не только текст причины.
        """
        return await self._log_repo.save(
            SpineCallLog(
                contract=contract,
                direction=SpineDirection.FROM_SOD,
                status=status,
                external_ids=list(external_ids),
                duration_ms=0,
                error=(error[:500] if error else None),
                response_body=(
                    None if response_body is None else dict(response_body)
                ),
                payload_version=payload_version,
                http_status=http_status,
                request_id=request_id or uuid.uuid4().hex,
            )
        )

    async def _log_attempts(
        self,
        request: SpineRequest,
        response: SpineResponse,
    ) -> None:
        attempts = response.attempts or [
            SpineAttempt(
                status=response.final_status,
                http_status=response.http_status,
                duration_ms=0,
                error=response.error,
            )
        ]
        for attempt in attempts:
            error = attempt.error
            skipped_reason: str | None = getattr(attempt, "skipped_reason", None)
            if error is None and skipped_reason:
                error = skipped_reason
            await self._log_repo.save(
                SpineCallLog(
                    contract=request.contract,
                    direction=SpineDirection.TO_SOD,
                    status=attempt.status,
                    external_ids=list(request.external_ids),
                    duration_ms=attempt.duration_ms,
                    error=error,
                    payload_version=request.payload_version,
                    http_status=attempt.http_status,
                    request_id=request.request_id,
                )
            )

    @staticmethod
    def _raise_for_status(response: SpineResponse) -> None:
        status = response.final_status
        if status == SpineCallStatus.OK:
            return
        if status == SpineCallStatus.SKIPPED:
            reason = ""
            if response.attempts:
                reason = getattr(response.attempts[0], "skipped_reason", "") or ""
            if "scope" in reason:
                raise SpineScopeError(reason)
            return
        if status == SpineCallStatus.TIMEOUT:
            raise SpineUnavailableError(response.error or "timeout")
        code = response.http_status
        envelope_code, details = _envelope(response.body)
        if code == 401:
            raise SpineAuthError(
                response.error or "unauthorized",
                code=envelope_code,
                details=details,
            )
        if code == 403:
            raise SpineScopeError(
                response.error or "forbidden",
                code=envelope_code,
                details=details,
            )
        if code == 404:
            raise SpineNotFoundError(
                response.error or "not found",
                code=envelope_code,
                details=details,
            )
        if code == 409:
            raise SpinePayloadConflictError(
                response.error or "conflict",
                code=envelope_code,
                details=details,
            )
        if code in (400, 422):
            raise SpinePayloadRejectedError(
                response.error or "rejected",
                code=envelope_code,
                details=details,
            )
        raise SpineUnavailableError(
            response.error or "spine unavailable",
            code=envelope_code,
            details=details,
        )


def _envelope(body: dict | None) -> tuple[str | None, dict]:
    """Разобрать конверт ошибок §2.2: `(code, details)`.

    `{"status": "error", "code": "idempotency_conflict", "error": "…",
    "details": {"reason": "value_already_set", …}}`. Конверт необязателен
    (прокси, старый роут): нет тела или полей — `(None, {})`, и вызывающая
    сторона остаётся на прежнем поведении по HTTP-коду.
    """
    if not isinstance(body, dict):
        return None, {}
    code = body.get("code")
    details = body.get("details")
    return (
        str(code) if isinstance(code, str) and code else None,
        dict(details) if isinstance(details, dict) else {},
    )
