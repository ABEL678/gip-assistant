"""ManagementDecisionService — решения со следом (шаг 5.2).

Правило: «решение без следа вниз не передаётся» (МАСТЕР-СПЕКА §0.6).
Статусы: предложено → утверждено → передано → реализовано → проверено.
«Реализовано/проверено» до 5.3 меняются только вручную ГИПом (или
администратором — шаг R2.x, привилегия по роли, а не по флагу).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    ACTION_STATUS_TRANSITION,
    ENTITY_MANAGEMENT_DECISION,
    DecisionJournalEntry,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
    ImplementationPlanItem,
)
from backend.src.domain.entities.management_decision import ManagementDecision
from backend.src.domain.entities.user import User
from backend.src.domain.ports.decision_journal import DecisionJournalRepository
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    ImplementationPlanRepository,
    ManagementDecisionRepository,
    ReleaseStageRepository,
)
from backend.src.domain.services.spine_sync_service import (
    K1_SCHEMA,
    SpineSyncService,
)
from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineCallStatus,
    UserRole,
)

_MAX_FORMULATION = 1000


class ManagementDecisionService:
    """Создание, утверждение и передача решений со следом."""

    def __init__(
        self,
        *,
        decision_repo: ManagementDecisionRepository,
        plan_repo: ImplementationPlanRepository,
        backlog_repo: BacklogItemRepository,
        stage_repo: ReleaseStageRepository,
        sync_service: SpineSyncService,
        journal_repo: DecisionJournalRepository | None = None,
    ) -> None:
        self._decision_repo = decision_repo
        self._plan_repo = plan_repo
        self._backlog_repo = backlog_repo
        self._stage_repo = stage_repo
        self._sync_service = sync_service
        self._journal_repo = journal_repo

    # ------------------------------------------------------------------
    # Создание
    # ------------------------------------------------------------------

    async def create_decision(
        self,
        *,
        project_id: UUID,
        release_stage_id: UUID,
        formulation: str,
        basis: ManagementDecisionBasis,
        basis_ref: str | None = None,
        created_by: UUID | None = None,
    ) -> ManagementDecision:
        text = (formulation or "").strip()
        if not 10 <= len(text) <= _MAX_FORMULATION:
            raise ValueError(
                "формулировка решения должна быть 10–1000 символов"
            )
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise ValueError(f"релиз-этап не найден: {release_stage_id}")
        if stage.project_id != project_id:
            raise ValueError("решение и релиз-этап из разных проектов")
        decision = ManagementDecision(
            project_id=project_id,
            release_stage_id=release_stage_id,
            formulation=text,
            basis=basis,
            basis_ref=basis_ref,
            created_by=created_by,
        )
        saved = await self._decision_repo.save(decision)
        await self._record_transition(
            saved,
            from_status=None,
            to_status=saved.status.value,
            actor_user_id=created_by,
            details={
                "basis": basis.value,
                "basis_ref": basis_ref,
            },
        )
        return saved

    async def create_plan(
        self,
        decision_id: UUID,
        *,
        payload_version: str = K1_SCHEMA,
    ) -> ImplementationPlan:
        decision = await self._require_decision(decision_id)
        existing = await self._plan_repo.list_by_decision(decision.id)
        next_version = max((p.version for p in existing), default=0) + 1
        plan = ImplementationPlan(
            management_decision_id=decision.id,
            payload_version=payload_version,
            version=next_version,
        )
        return await self._plan_repo.save(plan)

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
    ) -> ImplementationPlanItem:
        plan = await self._plan_repo.get(plan_id)
        if plan is None:
            raise ValueError(f"план не найден: {plan_id}")
        item = await self._backlog_repo.get(backlog_item_id)
        if item is None:
            raise ValueError(f"элемент состава не найден: {backlog_item_id}")
        decision = await self._require_decision(plan.management_decision_id)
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
        return await self._plan_repo.save_item(plan_item)

    async def mark_plan_ready(self, plan_id: UUID) -> ImplementationPlan:
        plan = await self._plan_repo.get(plan_id)
        if plan is None:
            raise ValueError(f"план не найден: {plan_id}")
        if plan.status == ImplementationPlanStatus.SENT:
            return plan
        await self._validate_trace(plan)
        plan.status = ImplementationPlanStatus.READY
        return await self._plan_repo.save(plan)

    # ------------------------------------------------------------------
    # Переходы решения
    # ------------------------------------------------------------------

    async def approve(
        self,
        decision_id: UUID,
        user: User,
        *,
        reason: str | None = None,
    ) -> ManagementDecision:
        self._require_gip(user)
        decision = await self._require_decision(decision_id)
        if decision.status != ManagementDecisionStatus.PROPOSED:
            raise ValueError(
                f"утверждать можно только предложенное решение "
                f"(текущий статус: {decision.status.value})"
            )
        previous = decision.status
        decision.status = ManagementDecisionStatus.APPROVED
        decision.approved_by = user.id
        decision.approved_at = datetime.now(UTC)
        saved = await self._decision_repo.save(decision)
        await self._record_transition(
            saved,
            from_status=previous.value,
            to_status=saved.status.value,
            actor_user_id=user.id,
            actor_role=user.role.value,
            reason=reason,
        )
        return saved

    async def send(
        self,
        decision_id: UUID,
        user: User,
        *,
        reason: str | None = None,
    ) -> tuple[object, object, ManagementDecision]:
        """Передать след вниз: К1 (trace) → К2 рамка.

        Возвращает `(K1PushResult, K2PushResult, decision)`. `sent` ставится
        сразу после успешной K1; K2 на статус решения не влияет.
        """
        self._require_gip(user)
        decision = await self._require_decision(decision_id)
        if decision.status != ManagementDecisionStatus.APPROVED:
            raise ValueError(
                "передавать можно только утверждённое решение "
                f"(текущий статус: {decision.status.value})"
            )
        plan = await self._plan_repo.active_for_decision(decision.id)
        if plan is None:
            raise ValueError(
                "решение без следа вниз не передаётся: нет активного плана"
            )
        await self._validate_trace(plan)
        if plan.status == ImplementationPlanStatus.DRAFT:
            plan.status = ImplementationPlanStatus.READY
            plan = await self._plan_repo.save(plan)

        k1 = await self._sync_service.push_backlog_items(
            decision.release_stage_id,
            mode="trace",
            decision=decision,
            plan=plan,
        )
        if k1.status == SpineCallStatus.OK:
            decision.status = ManagementDecisionStatus.SENT
            decision.sent_at = datetime.now(UTC)
            plan.status = ImplementationPlanStatus.SENT
            plan.sent_at = datetime.now(UTC)
            plan = await self._plan_repo.save(plan)
            decision = await self._decision_repo.save(decision)
            await self._record_transition(
                decision,
                from_status=ManagementDecisionStatus.APPROVED.value,
                to_status=ManagementDecisionStatus.SENT.value,
                actor_user_id=user.id,
                actor_role=user.role.value,
                reason=reason,
            )

        k2 = await self._sync_service.push_release_stage_calendar(
            decision.release_stage_id,
            decision=decision,
            plan=plan,
        )
        return k1, k2, decision

    async def mark_implemented(
        self,
        decision_id: UUID,
        user: User,
        *,
        reason: str | None = None,
    ) -> ManagementDecision:
        self._require_gip(user)
        decision = await self._require_decision(decision_id)
        if decision.status != ManagementDecisionStatus.SENT:
            raise ValueError("реализованным можно отметить только переданное")
        previous = decision.status
        decision.status = ManagementDecisionStatus.IMPLEMENTED
        decision.implemented_at = datetime.now(UTC)
        saved = await self._decision_repo.save(decision)
        await self._record_transition(
            saved,
            from_status=previous.value,
            to_status=saved.status.value,
            actor_user_id=user.id,
            actor_role=user.role.value,
            reason=reason,
        )
        return saved

    async def mark_verified(
        self,
        decision_id: UUID,
        user: User,
        *,
        reason: str | None = None,
    ) -> ManagementDecision:
        self._require_gip(user)
        decision = await self._require_decision(decision_id)
        if decision.status != ManagementDecisionStatus.IMPLEMENTED:
            raise ValueError("проверенным можно отметить только реализованное")
        previous = decision.status
        decision.status = ManagementDecisionStatus.VERIFIED
        decision.verified_at = datetime.now(UTC)
        saved = await self._decision_repo.save(decision)
        await self._record_transition(
            saved,
            from_status=previous.value,
            to_status=saved.status.value,
            actor_user_id=user.id,
            actor_role=user.role.value,
            reason=reason,
        )
        return saved

    async def get(self, decision_id: UUID) -> ManagementDecision | None:
        return await self._decision_repo.get(decision_id)

    async def _record_transition(
        self,
        decision: ManagementDecision,
        *,
        from_status: str | None,
        to_status: str,
        actor_user_id: UUID | None,
        actor_role: str | None = None,
        reason: str | None = None,
        details: dict | None = None,
    ) -> None:
        """Запись истории переходов ManagementDecision в единый журнал."""
        if self._journal_repo is None:
            return
        text = (reason or "").strip() or None
        await self._journal_repo.save(
            DecisionJournalEntry(
                project_id=decision.project_id,
                action=ACTION_STATUS_TRANSITION,
                entity_type=ENTITY_MANAGEMENT_DECISION,
                entity_id=decision.id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                reason=text,
                from_status=from_status,
                to_status=to_status,
                details=details,
            )
        )

    # ------------------------------------------------------------------
    # Проверки
    # ------------------------------------------------------------------

    async def _require_decision(self, decision_id: UUID) -> ManagementDecision:
        decision = await self._decision_repo.get(decision_id)
        if decision is None:
            raise ValueError(f"решение не найдено: {decision_id}")
        return decision

    @staticmethod
    def _require_gip(user: User) -> None:
        """Переходы решения — ГИП или администратор (R2.x: роль, не флаг).

        Матрица прав (`ROLE_OPERATIONS`) даёт `ADMIN` полный доступ, поэтому
        прежняя проверка «только `GIP`» отдавала администратору отказ на
        approve/send/implemented/verified (аудит R3.1, F3). Дубль остаётся
        осознанно: сервис вызывается и в обход роутов (тесты, скрипты), и
        граница API не единственный вход.
        """
        if not (user.is_administrator() or user.role == UserRole.GIP):
            raise PermissionError("действие доступно только ГИПу")

    async def _validate_trace(self, plan: ImplementationPlan) -> None:
        if not plan.items:
            raise ValueError(
                "решение без следа вниз не передаётся: план пуст"
            )
        decision = await self._require_decision(plan.management_decision_id)
        for item in plan.items:
            backlog = await self._backlog_repo.get(item.backlog_item_id)
            if backlog is None:
                raise ValueError(
                    f"элемент состава не найден: {item.backlog_item_id}"
                )
            if backlog.project_id != decision.project_id:
                raise ValueError("элемент следа из другого проекта")
            if backlog.release_stage_id != decision.release_stage_id:
                raise ValueError("элемент следа из другого этапа")
            self._validate_item(
                plan_start_date=item.plan_start_date,
                plan_end_date=item.plan_end_date,
                man_hours=item.man_hours,
                dod_criteria=item.dod_criteria,
            )

    @staticmethod
    def _validate_item(
        *,
        plan_start_date: date,
        plan_end_date: date,
        man_hours: Decimal,
        dod_criteria: list[str],
    ) -> None:
        if plan_start_date > plan_end_date:
            raise ValueError("план-период: начало позже окончания")
        if Decimal(str(man_hours)) <= 0:
            raise ValueError("человеко-часы должны быть > 0")
        if not [c for c in dod_criteria if c.strip()]:
            raise ValueError("DoD-критерии не заполнены")
