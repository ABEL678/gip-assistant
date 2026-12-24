"""План реализации ManagementDecision (G-B08) — выделено из сервиса решений.

Публичные методы попадают в `ManagementDecisionService` как mixin: роуты и
DI не меняются. Правила G-B08:
* план создаётся только у утверждённого решения (`approved`);
* править план и его строки можно только пока решение `approved`, а план —
  `draft`/`ready` (после передачи `sent` след заморожен);
* каждая версия плана — отдельная строка (`version = max + 1`);
* каждое создание/изменение/удаление строки пишется в журнал (G-B06) с
  актором, ролью, основанием и результатом.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    ACTION_ADD_PLAN_ITEM,
    ACTION_CREATE_PLAN,
    ACTION_MARK_PLAN_READY,
    ACTION_REMOVE_PLAN_ITEM,
    ACTION_UPDATE_PLAN,
    ACTION_UPDATE_PLAN_ITEM,
    ENTITY_IMPLEMENTATION_PLAN,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.user import User
from backend.src.domain.services.spine_sync_service import K1_SCHEMA
from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionStatus,
)

_MAX_PAYLOAD_VERSION = 50
_PLAN_EDITABLE_STATUSES = frozenset(
    {ImplementationPlanStatus.DRAFT, ImplementationPlanStatus.READY}
)


class DecisionConflictError(ValueError):
    """Конфликт состояния решения/плана реализации (на границе API → 409).

    Наследник `ValueError`: прежние вызовы сервиса ловили `ValueError`, а
    HTTP-роуты различают конфликт состояния (409) и неверные данные запроса
    (400) до широкого `except ValueError`.
    """


class PlanNotFoundError(LookupError):
    """План реализации или его строка не найдены (на границе API → 404)."""


def _as_date(value: Any, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as err:
        raise ValueError(f"{label}: ожидается дата ISO (YYYY-MM-DD)") from err


def _as_decimal(value: Any, label: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as err:
        raise ValueError(f"{label}: ожидается число") from err


class ImplementationPlanOperations:
    """Mixin с операциями плана реализации для ManagementDecisionService."""

    _plan_repo: Any
    _decision_repo: Any
    _backlog_repo: Any
    _journal_repo: Any

    async def get_plan(self, plan_id: UUID) -> ImplementationPlan | None:
        return await self._plan_repo.get(plan_id)

    async def list_plans(self, decision_id: UUID) -> list[ImplementationPlan]:
        return await self._plan_repo.list_by_decision(decision_id)

    async def get_plan_item(self, item_id: UUID) -> ImplementationPlanItem | None:
        return await self._plan_repo.get_item(item_id)

    async def create_plan(
        self,
        decision_id: UUID,
        *,
        payload_version: str | None = None,
        actor: User | None = None,
        reason: str | None = None,
    ) -> ImplementationPlan:
        """Новая версия плана — только у утверждённого решения.

        Черновик решения (`proposed`) плана не получает: по ТЗ 8.0 §5.7.3
        план несёт утверждённое решение, а до утверждения это ещё кандидат.
        """
        # Версия = max + 1: блокировка решения сериализует параллельные
        # create_plan (и send), чтобы два запроса не вычислили одну версию.
        # Второй рубеж — UNIQUE(management_decision_id, version)
        # (`uq_implementation_plans_decision_version`).
        decision = await self._require_decision_for_update(decision_id)
        if decision.status != ManagementDecisionStatus.APPROVED:
            raise DecisionConflictError(
                "план реализации создаётся только для утверждённого решения "
                f"(текущий статус: {decision.status.value})"
            )
        version_text = (payload_version or K1_SCHEMA).strip()
        if not 1 <= len(version_text) <= _MAX_PAYLOAD_VERSION:
            raise ValueError("payload_version — 1–50 символов")
        existing = await self._plan_repo.list_by_decision(decision.id)
        next_version = max((p.version for p in existing), default=0) + 1
        plan = ImplementationPlan(
            management_decision_id=decision.id,
            payload_version=version_text,
            version=next_version,
        )
        saved = await self._plan_repo.save(plan)
        await self._record_plan_event(
            saved,
            decision,
            ACTION_CREATE_PLAN,
            actor=actor,
            reason=reason,
            details={"payload_version": saved.payload_version},
        )
        return saved

    async def update_plan(
        self,
        plan_id: UUID,
        *,
        changes: dict[str, Any],
        actor: User | None = None,
        reason: str | None = None,
    ) -> ImplementationPlan:
        """Правка черновика плана (только `payload_version`) до передачи."""
        plan, decision = await self._lock_plan_with_decision(plan_id)
        self._ensure_plan_editable(plan, decision)
        changed: list[str] = []
        if "payload_version" in changes:
            raw = changes["payload_version"]
            if raw is None:
                raise ValueError("payload_version не может быть пустым")
            text = str(raw).strip()
            if not 1 <= len(text) <= _MAX_PAYLOAD_VERSION:
                raise ValueError("payload_version — 1–50 символов")
            if text != plan.payload_version:
                plan.payload_version = text
                changed.append("payload_version")
        if not changed:
            return plan
        saved = await self._plan_repo.save(plan)
        saved.items = plan.items  # save() не возвращает строки плана
        await self._record_plan_event(
            saved,
            decision,
            ACTION_UPDATE_PLAN,
            actor=actor,
            reason=reason,
            from_status=saved.status,
            details={
                "changed": changed,
                "payload_version": saved.payload_version,
            },
        )
        return saved

    async def add_plan_item(
        self,
        plan_id: UUID,
        *,
        backlog_item_id: UUID,
        plan_start_date: date,
        plan_end_date: date,
        man_hours: Decimal,
        dod_criteria: list[str],
        priority: int | None = None,
        order_index: int = 0,
        actor: User | None = None,
        reason: str | None = None,
    ) -> ImplementationPlanItem:
        plan, decision = await self._lock_plan_with_decision(plan_id)
        self._ensure_plan_editable(plan, decision)
        item = await self._backlog_repo.get(backlog_item_id)
        if item is None:
            raise ValueError(f"элемент состава не найден: {backlog_item_id}")
        if item.project_id != decision.project_id:
            raise ValueError("элемент состава и решение из разных проектов")
        if item.release_stage_id != decision.release_stage_id:
            raise ValueError("элемент состава не относится к этапу решения")
        self._validate_item(
            plan_start_date=plan_start_date,
            plan_end_date=plan_end_date,
            man_hours=man_hours,
            dod_criteria=dod_criteria,
        )
        if priority is not None and not 1 <= priority <= 5:
            raise ValueError("приоритет должен быть в диапазоне 1–5")
        if order_index < 0:
            raise ValueError("order_index не может быть отрицательным")
        if any(i.backlog_item_id == backlog_item_id for i in plan.items):
            raise DecisionConflictError(
                "элемент состава уже включён в этот план реализации"
            )
        plan_item = ImplementationPlanItem(
            implementation_plan_id=plan_id,
            backlog_item_id=backlog_item_id,
            plan_start_date=plan_start_date,
            plan_end_date=plan_end_date,
            man_hours=Decimal(str(man_hours)),
            dod_criteria=[c for c in dod_criteria if c.strip()],
            priority=priority,
            order_index=order_index,
        )
        saved = await self._plan_repo.save_item(plan_item)
        await self._record_plan_event(
            plan,
            decision,
            ACTION_ADD_PLAN_ITEM,
            actor=actor,
            reason=reason,
            from_status=plan.status,
            details={
                "item_id": str(saved.id),
                "backlog_item_id": str(saved.backlog_item_id),
                "plan_start_date": saved.plan_start_date.isoformat(),
                "plan_end_date": saved.plan_end_date.isoformat(),
                "man_hours": str(saved.man_hours),
                "dod_criteria": list(saved.dod_criteria),
                "priority": saved.priority,
                "order_index": saved.order_index,
            },
        )
        return saved

    async def update_plan_item(
        self,
        plan_id: UUID,
        item_id: UUID,
        *,
        changes: dict[str, Any],
        actor: User | None = None,
        reason: str | None = None,
    ) -> ImplementationPlanItem:
        """Правка строки плана (план-периоды, часы, DoD, приоритет, порядок)."""
        plan, decision = await self._lock_plan_with_decision(plan_id)
        self._ensure_plan_editable(plan, decision)
        item = await self._plan_repo.get_item_for_update(item_id)
        if item is None or item.implementation_plan_id != plan.id:
            raise PlanNotFoundError(
                f"строка плана реализации не найдена: {item_id}"
            )
        changed: list[str] = []
        start = item.plan_start_date
        end = item.plan_end_date
        hours = item.man_hours
        dod = list(item.dod_criteria)
        priority = item.priority
        order_index = item.order_index
        if "plan_start_date" in changes:
            if changes["plan_start_date"] is None:
                raise ValueError("plan_start_date не может быть пустым")
            start = _as_date(changes["plan_start_date"], "plan_start_date")
            if start != item.plan_start_date:
                changed.append("plan_start_date")
        if "plan_end_date" in changes:
            if changes["plan_end_date"] is None:
                raise ValueError("plan_end_date не может быть пустым")
            end = _as_date(changes["plan_end_date"], "plan_end_date")
            if end != item.plan_end_date:
                changed.append("plan_end_date")
        if "man_hours" in changes:
            if changes["man_hours"] is None:
                raise ValueError("man_hours не может быть пустым")
            hours = _as_decimal(changes["man_hours"], "man_hours")
            if hours != item.man_hours:
                changed.append("man_hours")
        if "dod_criteria" in changes:
            raw = changes["dod_criteria"]
            if raw is None:
                raise ValueError("dod_criteria не может быть пустым")
            if not isinstance(raw, (list, tuple)) or not all(
                isinstance(c, str) for c in raw
            ):
                raise ValueError("dod_criteria — список строк")
            dod = [c for c in raw if c.strip()]
            if dod != list(item.dod_criteria):
                changed.append("dod_criteria")
        if "priority" in changes:
            raw = changes["priority"]
            if raw is not None and (
                not isinstance(raw, int)
                or isinstance(raw, bool)
                or not 1 <= raw <= 5
            ):
                raise ValueError("приоритет должен быть в диапазоне 1–5")
            if raw != item.priority:
                priority = raw
                changed.append("priority")
        if "order_index" in changes:
            raw = changes["order_index"]
            if (
                not isinstance(raw, int)
                or isinstance(raw, bool)
                or raw < 0
            ):
                raise ValueError("order_index — целое число ≥ 0")
            if raw != item.order_index:
                order_index = raw
                changed.append("order_index")
        self._validate_item(
            plan_start_date=start,
            plan_end_date=end,
            man_hours=hours,
            dod_criteria=dod,
        )
        if not changed:
            return item
        item.plan_start_date = start
        item.plan_end_date = end
        item.man_hours = hours
        item.dod_criteria = dod
        item.priority = priority
        item.order_index = order_index
        saved = await self._plan_repo.save_item(item)
        await self._record_plan_event(
            plan,
            decision,
            ACTION_UPDATE_PLAN_ITEM,
            actor=actor,
            reason=reason,
            from_status=plan.status,
            details={
                "item_id": str(saved.id),
                "backlog_item_id": str(saved.backlog_item_id),
                "changed": changed,
                "plan_start_date": saved.plan_start_date.isoformat(),
                "plan_end_date": saved.plan_end_date.isoformat(),
                "man_hours": str(saved.man_hours),
                "dod_criteria": list(saved.dod_criteria),
                "priority": saved.priority,
                "order_index": saved.order_index,
            },
        )
        return saved

    async def remove_plan_item(
        self,
        plan_id: UUID,
        item_id: UUID,
        *,
        actor: User | None = None,
        reason: str | None = None,
    ) -> None:
        plan, decision = await self._lock_plan_with_decision(plan_id)
        self._ensure_plan_editable(plan, decision)
        item = await self._plan_repo.get_item_for_update(item_id)
        if item is None or item.implementation_plan_id != plan.id:
            raise PlanNotFoundError(
                f"строка плана реализации не найдена: {item_id}"
            )
        await self._plan_repo.delete_item(item_id)
        await self._record_plan_event(
            plan,
            decision,
            ACTION_REMOVE_PLAN_ITEM,
            actor=actor,
            reason=reason,
            from_status=plan.status,
            details={
                "item_id": str(item.id),
                "backlog_item_id": str(item.backlog_item_id),
            },
        )

    async def mark_plan_ready(
        self,
        plan_id: UUID,
        *,
        actor: User | None = None,
        reason: str | None = None,
    ) -> ImplementationPlan:
        plan, decision = await self._lock_plan_with_decision(plan_id)
        if plan.status == ImplementationPlanStatus.SENT:
            return plan
        if decision.status != ManagementDecisionStatus.APPROVED:
            raise DecisionConflictError(
                "готовым к передаче можно объявить план только у "
                f"утверждённого решения (статус решения: {decision.status.value})"
            )
        if plan.status == ImplementationPlanStatus.READY:
            return plan
        await self._validate_trace(plan)
        previous = plan.status
        plan.status = ImplementationPlanStatus.READY
        saved = await self._plan_repo.save(plan)
        saved.items = plan.items  # save() не возвращает строки плана
        await self._record_plan_event(
            saved,
            decision,
            ACTION_MARK_PLAN_READY,
            actor=actor,
            reason=reason,
            from_status=previous,
            details={"items": len(plan.items)},
        )
        return saved

    # ------------------------------------------------------------------
    # Журнал и проверки плана
    # ------------------------------------------------------------------

    async def _record_plan_event(
        self,
        plan: ImplementationPlan,
        decision: ManagementDecision,
        action: str,
        *,
        actor: User | None,
        reason: str | None = None,
        from_status: str | ImplementationPlanStatus | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "management_decision_id": str(decision.id),
            "version": plan.version,
            "plan_status": plan.status.value,
        }
        if details:
            payload.update(details)
        await self._record_event(
            project_id=decision.project_id,
            action=action,
            entity_type=ENTITY_IMPLEMENTATION_PLAN,
            entity_id=plan.id,
            actor=actor,
            reason=reason,
            from_status=(
                from_status.value
                if isinstance(from_status, ImplementationPlanStatus)
                else from_status
            ),
            to_status=plan.status.value,
            details=payload,
        )

    async def _require_plan(self, plan_id: UUID) -> ImplementationPlan:
        plan = await self._plan_repo.get(plan_id)
        if plan is None:
            raise PlanNotFoundError(f"план реализации не найден: {plan_id}")
        return plan

    async def _require_plan_for_update(
        self, plan_id: UUID
    ) -> ImplementationPlan:
        """План со строками под блокировкой строки и перечитыванием из БД."""
        plan = await self._plan_repo.get_for_update(plan_id)
        if plan is None:
            raise PlanNotFoundError(f"план реализации не найден: {plan_id}")
        return plan

    async def _lock_plan_with_decision(
        self, plan_id: UUID
    ) -> tuple[ImplementationPlan, ManagementDecision]:
        """Сериализовать изменение плана блокировкой его решения.

        Единый порядок захвата для всех изменяющих операций G-B08:
        1) неблокирующее чтение плана — только чтобы узнать decision_id;
        2) `SELECT ... FOR UPDATE` решения (сериализует все переходы решения,
           create/send и правки его планов);
        3) `SELECT ... FOR UPDATE` плана с `populate_existing` — план и его
           строки перечитываются уже после ожидания, чтобы не работать с
           устаревшей копией из identity map.
        """
        plan = await self._require_plan(plan_id)
        decision = await self._require_decision_for_update(
            plan.management_decision_id
        )
        plan = await self._require_plan_for_update(plan.id)
        return plan, decision

    @staticmethod
    def _ensure_plan_editable(
        plan: ImplementationPlan, decision: ManagementDecision
    ) -> None:
        if decision.status != ManagementDecisionStatus.APPROVED:
            raise DecisionConflictError(
                "план реализации можно менять только у утверждённого решения "
                f"(статус решения: {decision.status.value})"
            )
        if plan.status not in _PLAN_EDITABLE_STATUSES:
            raise DecisionConflictError(
                "план реализации уже не редактируется "
                f"(статус плана: {plan.status.value})"
            )
