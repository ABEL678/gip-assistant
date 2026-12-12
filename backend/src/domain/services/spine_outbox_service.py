"""SpineOutboxService — доставка недоставленных вызовов (шаг 5.2).

Отказ СОД не блокирует Ассистента (§0.3 п. 4): вызовы уходят в очередь,
разбираются с экспоненциальным backoff и лимитом попыток; после доставки
догоняются статусы решения/плана и обновляется реестр external_id.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
from backend.src.domain.entities.spine_outbox import SpineOutboxEntry
from backend.src.domain.ports.repositories import (
    ExternalIdLinkRepository,
    ImplementationPlanRepository,
    ManagementDecisionRepository,
    SpineOutboxRepository,
)
from backend.src.domain.ports.spine_port import SpineError, SpineRequest
from backend.src.domain.services.spine_call_service import SpineCallService
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    ImplementationPlanStatus,
    ManagementDecisionStatus,
    SpineCallStatus,
    SpineContract,
    SpineOutboxStatus,
)
from backend.src.domain.value_objects.spine import (
    link_idempotency_key,
    parse_rejected_elements,
)

logger = logging.getLogger(__name__)


@dataclass
class OutboxProcessResult:
    """Итог разбора очереди (никогда не бросает наружу)."""

    processed: int = 0
    sent: int = 0
    failed: int = 0
    dead: int = 0
    errors: list[str] = field(default_factory=list)


class SpineOutboxService:
    """Очередь недоставленного + догонка статусов после доставки."""

    def __init__(
        self,
        *,
        outbox_repo: SpineOutboxRepository,
        link_repo: ExternalIdLinkRepository,
        decision_repo: ManagementDecisionRepository,
        plan_repo: ImplementationPlanRepository,
        call_service: SpineCallService,
        max_attempts: int = 5,
        backoff_base_seconds: int = 60,
        backoff_max_seconds: int = 3600,
    ) -> None:
        self._outbox_repo = outbox_repo
        self._link_repo = link_repo
        self._decision_repo = decision_repo
        self._plan_repo = plan_repo
        self._call_service = call_service
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base_seconds
        self._backoff_max = backoff_max_seconds

    async def enqueue(
        self,
        entry: SpineOutboxEntry,
        *,
        force: bool = False,
    ) -> SpineOutboxEntry:
        """Поставить в очередь; `force` оживляет dead-строку с тем же ключом."""
        if force:
            await self._outbox_repo.reset_dead(entry.call_key)
        return await self._outbox_repo.add(entry)

    async def process_due(self, limit: int = 10) -> OutboxProcessResult:
        result = OutboxProcessResult()
        try:
            due = await self._outbox_repo.claim_due(limit)
        except Exception as err:  # noqa: BLE001 - очередь не роняет запрос
            # Ошибка выбора очереди (БД недоступна) не выходит наружу:
            # обработка не начинается, результат возвращается (§6.3 плана).
            result.errors.append(
                f"claim_due {type(err).__name__}: {err}"[:200]
            )
            return result
        for entry in due:
            result.processed += 1
            try:
                await self._process_one(entry, result)
            except Exception as err:  # noqa: BLE001 - очередь не роняет запрос
                # Никакая ошибка разбора не выходит наружу (§1.5 плана).
                try:
                    await self._fail(
                        entry,
                        f"{type(err).__name__}: {err}",
                        result,
                        http_status=None,
                    )
                except Exception:  # noqa: BLE001 - БД недоступна: молча
                    result.errors.append(
                        f"outbox fail write error: {type(err).__name__}"[:200]
                    )
        return result

    async def _process_one(
        self,
        entry: SpineOutboxEntry,
        result: OutboxProcessResult,
    ) -> None:
        request = SpineRequest(
            contract=entry.contract,
            path=entry.path,
            payload=dict(entry.payload),
            payload_version=entry.payload_version,
            call_key=entry.call_key,
            external_ids=list(entry.external_ids),
            request_id=entry.id.hex,
            method=entry.method,
        )
        try:
            response = await self._call_service.execute(request)
        except SpineError as err:
            await self._fail(entry, str(err), result, http_status=None)
            return

        if response.final_status == SpineCallStatus.SKIPPED:
            # Спайн выключен: строку не трогаем (доставим при включении).
            await self._outbox_repo.mark_failed(
                entry.id,
                error="spine skipped (disabled/scope)",
                http_status=None,
                next_attempt_at=self._next_attempt(entry),
                dead=False,
            )
            result.failed += 1
            return

        await self._outbox_repo.mark_sent(entry.id)
        result.sent += 1
        # Аудит К1 (B1): отклонённые приёмником элементы не считаются
        # доставленными — их строки реестра не фиксируются, повтор обязателен
        # (§7.3 ред. 2.7). Строка очереди при этом закрывается как `sent`:
        # отправка состоялась, а повтор идёт обычным проходом К1 (по отсутствию
        # хеша в реестре), а не вторым дублем из очереди.
        rejected = parse_rejected_elements(response.body)
        if rejected:
            logger.warning(
                "очередь К1: СОД отклонил %d элементов, повтор обязателен: %s",
                len(rejected),
                "; ".join(record.as_diagnostic() for record in rejected)[:800],
            )
        # Побочные эффекты после доставки не должны ронять разбор: строка
        # уже sent, ошибка реестра/статусов — только диагностика.
        try:
            await self._apply_registry_updates(
                entry, {record.external_id for record in rejected}
            )
            await self._advance_statuses(entry)
        except Exception as err:  # noqa: BLE001 - доставка уже состоялась
            result.errors.append(
                f"post-delivery {type(err).__name__}: {err}"[:200]
            )

    async def _fail(
        self,
        entry: SpineOutboxEntry,
        error: str,
        result: OutboxProcessResult,
        *,
        http_status: int | None,
    ) -> None:
        attempts = entry.attempts + 1
        dead = attempts >= entry.max_attempts
        await self._outbox_repo.mark_failed(
            entry.id,
            error=error[:500],
            http_status=http_status,
            next_attempt_at=None if dead else self._next_attempt(entry),
            dead=dead,
        )
        if dead:
            result.dead += 1
        else:
            result.failed += 1
        result.errors.append(error[:200])

    def _next_attempt(self, entry: SpineOutboxEntry) -> datetime:
        exponent = max(0, entry.attempts)
        delay = min(self._backoff_base * (2**exponent), self._backoff_max)
        return datetime.now(UTC) + timedelta(seconds=delay)

    async def _apply_registry_updates(
        self,
        entry: SpineOutboxEntry,
        rejected_ids: set[str] | None = None,
    ) -> None:
        for update in entry.registry_updates or []:
            if rejected_ids and str(update.get("external_id")) in rejected_ids:
                # Аудит К1 (B1): отклонённый элемент не доставлен — хеш не
                # фиксируется, следующий проход К1 отправит его повторно.
                continue
            try:
                object_type = ExternalIdObjectType(update["object_type"])
                object_id = UUID(str(update["object_id"]))
                payload_version = str(update["payload_version"])
                payload_hash = update.get("payload_hash")
                external_id = str(update["external_id"])
                source = ExternalIdSource(
                    str(update.get("source") or ExternalIdSource.ASSISTANT.value)
                )
            except (KeyError, ValueError):
                continue
            link = ExternalIdLink(
                object_type=object_type,
                object_id=object_id,
                source=source,
                external_id=external_id,
                payload_version=payload_version,
                idempotency_key=link_idempotency_key(
                    source, external_id, payload_version
                ),
                payload_hash=payload_hash,
            )
            try:
                await self._link_repo.supersede(link)
            except ExternalIdLinkConflictError:
                # Конфликт реестра — сигнал для человека, очередь не роняем.
                continue

    async def _advance_statuses(self, entry: SpineOutboxEntry) -> None:
        if entry.management_decision_id is None:
            return
        decision = await self._decision_repo.get(entry.management_decision_id)
        if (
            decision is not None
            and decision.status == ManagementDecisionStatus.APPROVED
        ):
            decision.status = ManagementDecisionStatus.SENT
            decision.sent_at = datetime.now(UTC)
            await self._decision_repo.save(decision)

        if entry.implementation_plan_id is None:
            return
        plan = await self._plan_repo.get(entry.implementation_plan_id)
        if plan is not None and plan.status != ImplementationPlanStatus.SENT:
            plan.status = ImplementationPlanStatus.SENT
            plan.sent_at = datetime.now(UTC)
            await self._plan_repo.save(plan)

    async def reset_dead(self, call_key: str) -> bool:
        """Явное оживление dead-строки (действие ГИПа)."""
        return await self._outbox_repo.reset_dead(call_key)

    async def supersede_pending(
        self,
        contract: SpineContract,
        external_ids: list[str],
        keep_call_key: str,
        *,
        mode: str,
        decision_id: UUID | None,
    ) -> int:
        """Погасить устаревшие pending/in_flight того же режима/решения."""
        return await self._outbox_repo.supersede_pending(
            contract,
            external_ids,
            keep_call_key,
            mode=mode,
            decision_id=decision_id,
        )

    async def status_counts(self) -> dict[str, int]:
        return await self._outbox_repo.count_by_status()


def outbox_is_pending(entry: SpineOutboxEntry) -> bool:
    """Служебная проверка статуса (health/тесты)."""
    return entry.status == SpineOutboxStatus.PENDING
