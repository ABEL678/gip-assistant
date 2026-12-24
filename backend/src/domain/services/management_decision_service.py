"""ManagementDecisionService — решения со следом (шаг 5.2, API-контур G-B08).

Правило: «решение без следа вниз не передаётся» (МАСТЕР-СПЕКА §0.6).
Статусы: предложено → утверждено → передано → реализовано → проверено.
«Реализовано/проверено» до 5.3 меняются только вручную ГИПом (или
администратором — шаг R2.x, привилегия по роли, а не по флагу).

G-B08: полный HTTP-контур решений и реализации:
* черновик решения (`proposed`) создаётся и правится до утверждения;
* план реализации (`ImplementationPlan`) — в `management_decision_plan.py`
  (mixin `ImplementationPlanOperations`): создаётся только у утверждённого
  решения, правится только до передачи (решение `approved`, план
  `draft`/`ready`);
* `send` идемпотентна: повтор по уже переданному решению ничего не пишет
  (ни перехода, ни журнала, ни вызовов СОД) и возвращает `skipped`;
* «реализовано» нельзя отметить без переданного плана;
* каждое создание/изменение/переход пишется в единый журнал (G-B06) с
  актором, ролью, основанием и результатом.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from backend.src.domain.entities.decision_journal import (
    ACTION_STATUS_TRANSITION,
    ACTION_UPDATE_DECISION_DRAFT,
    ENTITY_DECISION_PROPOSAL,
    ENTITY_MANAGEMENT_DECISION,
    DecisionJournalEntry,
)
from backend.src.domain.entities.implementation_plan import (
    ImplementationPlan,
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
from backend.src.domain.ports.spine_port import SpineError
from backend.src.domain.services.decision_proposal_service import (
    DecisionProposalService,
)
from backend.src.domain.services.management_decision_plan import (
    DecisionConflictError,
    ImplementationPlanOperations,
    PlanNotFoundError,
)
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.services.spine_sync_service import SpineSyncService
from backend.src.domain.value_objects.enums import (
    ImplementationPlanStatus,
    ManagementDecisionBasis,
    ManagementDecisionStatus,
    SpineCallStatus,
    UserRole,
)
from backend.src.domain.value_objects.spine import K1PushResult, K2PushResult

# Публичные имена раздела плана реэкспортируются для роутов/тестов.
__all__ = [
    "DecisionConflictError",
    "ManagementDecisionService",
    "PlanNotFoundError",
]

_MAX_FORMULATION = 1000
_MAX_RATIONALE = 4000
_MAX_BASIS_REF = 300
_MAX_REASON = 2000


def _clean_text(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


class ManagementDecisionService(ImplementationPlanOperations):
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
        proposal_service: DecisionProposalService | None = None,
    ) -> None:
        self._decision_repo = decision_repo
        self._plan_repo = plan_repo
        self._backlog_repo = backlog_repo
        self._stage_repo = stage_repo
        self._sync_service = sync_service
        self._journal_repo = journal_repo
        # Валидатор принадлежности `proposal_id` проекту (G-B08, MINOR):
        # предложения эфемерны и детерминированно порождаются из целей
        # проекта, поэтому принадлежность проверяется их пересчётом, а не
        # чтением строки. Без валидатора указанный `proposal_id` отклоняется
        # (fail-closed), чтобы след «из предложения» нельзя было подделать.
        self._proposal_service = proposal_service

    # ------------------------------------------------------------------
    # Создание и правка черновика решения
    # ------------------------------------------------------------------

    async def create_decision(
        self,
        *,
        project_id: UUID,
        release_stage_id: UUID,
        formulation: str,
        basis: ManagementDecisionBasis,
        basis_ref: str | None = None,
        rationale: str | None = None,
        proposal_id: UUID | None = None,
        created_by: UUID | None = None,
        actor_role: str | None = None,
        reason: str | None = None,
    ) -> ManagementDecision:
        text = (formulation or "").strip()
        if not 10 <= len(text) <= _MAX_FORMULATION:
            raise ValueError(
                "формулировка решения должна быть 10–1000 символов"
            )
        cleaned_rationale = _clean_text(rationale)
        if cleaned_rationale is not None and len(cleaned_rationale) > _MAX_RATIONALE:
            raise ValueError("обоснование решения — не более 4000 символов")
        cleaned_basis_ref = _clean_text(basis_ref)
        if cleaned_basis_ref is not None and len(cleaned_basis_ref) > _MAX_BASIS_REF:
            raise ValueError("ссылка на основание — не более 300 символов")
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None or stage.project_id != project_id:
            # Один текст на «этапа нет» и «этап чужого проекта»: иначе ответ
            # стал бы оракулом существования чужих этапов.
            raise ValueError(
                "релиз-этап не найден в проекте решения"
            )
        # G-B06: след «из предложения» — только если proposal_id передан;
        # отклонённое предложение черновик не порождает (409 на границе API).
        if proposal_id is not None and self._journal_repo is not None:
            rejection = await self._journal_repo.latest_rejection(
                project_id=project_id, proposal_id=proposal_id
            )
            if (
                rejection is not None
                and rejection.entity_type == ENTITY_DECISION_PROPOSAL
            ):
                raise ProposalConflictError(
                    "Предложение решения отклонено — создать по нему черновик "
                    "нельзя; обновите список предложений"
                )
        # G-B08 (MINOR): след «из предложения» — только если предложение
        # действительно порождается этим проектом. Чужой/несуществующий
        # proposal_id отклоняется до создания решения и записи журнала.
        if proposal_id is not None:
            await self._ensure_proposal_in_project(project_id, proposal_id)
        decision = ManagementDecision(
            project_id=project_id,
            release_stage_id=release_stage_id,
            formulation=text,
            basis=basis,
            rationale=cleaned_rationale,
            basis_ref=cleaned_basis_ref,
            created_by=created_by,
        )
        saved = await self._decision_repo.save(decision)
        details: dict[str, Any] = {
            "basis": basis.value,
            "basis_ref": cleaned_basis_ref,
        }
        if cleaned_rationale is not None:
            details["rationale"] = cleaned_rationale
        if proposal_id is not None:
            details["proposal_id"] = str(proposal_id)
        await self._record_transition(
            saved,
            from_status=None,
            to_status=saved.status.value,
            actor_user_id=created_by,
            actor_role=actor_role,
            reason=reason,
            details=details,
            proposal_id=proposal_id,
        )
        return saved

    async def update_decision_draft(
        self,
        decision_id: UUID,
        *,
        actor: User | None = None,
        changes: dict[str, Any],
        reason: str | None = None,
    ) -> ManagementDecision:
        """Правка черновика решения — только в статусе `proposed`.

        `changes` — только переданные клиентом поля (``exclude_unset``):
        `formulation`, `rationale`, `basis`, `basis_ref`. Пустое изменение
        возвращает решение без записи в журнал (идемпотентный повтор).
        """
        # Блокировка решения (G-B08): проверка статуса `proposed` и запись
        # идут под одной блокировкой строки. Параллельные правки/approve
        # сериализуются: после ожидания видно свежее состояние (populate_existing
        # в get_for_update), а не устаревшую копию из identity map.
        decision = await self._require_decision_for_update(decision_id)
        if decision.status != ManagementDecisionStatus.PROPOSED:
            raise DecisionConflictError(
                "изменять черновик можно только в статусе proposed "
                f"(текущий статус: {decision.status.value})"
            )
        changed: list[str] = []
        if "formulation" in changes:
            raw = changes["formulation"]
            text = (raw or "").strip() if isinstance(raw, str) else ""
            if not 10 <= len(text) <= _MAX_FORMULATION:
                raise ValueError(
                    "формулировка решения должна быть 10–1000 символов"
                )
            if text != decision.formulation:
                decision.formulation = text
                changed.append("formulation")
        if "rationale" in changes:
            raw = changes["rationale"]
            if raw is not None and not isinstance(raw, str):
                raise ValueError("обоснование решения должно быть строкой")
            text = _clean_text(raw)
            if text is not None and len(text) > _MAX_RATIONALE:
                raise ValueError("обоснование решения — не более 4000 символов")
            if text != decision.rationale:
                decision.rationale = text
                changed.append("rationale")
        if "basis" in changes:
            raw = changes["basis"]
            if raw is None:
                raise ValueError("основание решения не может быть пустым")
            basis = (
                raw
                if isinstance(raw, ManagementDecisionBasis)
                else ManagementDecisionBasis(str(raw))
            )
            if basis != decision.basis:
                decision.basis = basis
                changed.append("basis")
        if "basis_ref" in changes:
            raw = changes["basis_ref"]
            if raw is not None and not isinstance(raw, str):
                raise ValueError("ссылка на основание должна быть строкой")
            text = _clean_text(raw)
            if text is not None and len(text) > _MAX_BASIS_REF:
                raise ValueError("ссылка на основание — не более 300 символов")
            if text != decision.basis_ref:
                decision.basis_ref = text
                changed.append("basis_ref")
        if not changed:
            return decision
        saved = await self._decision_repo.save(decision)
        await self._record_event(
            project_id=saved.project_id,
            action=ACTION_UPDATE_DECISION_DRAFT,
            entity_type=ENTITY_MANAGEMENT_DECISION,
            entity_id=saved.id,
            actor=actor,
            reason=reason,
            from_status=saved.status.value,
            to_status=saved.status.value,
            details={
                "changed": changed,
                "formulation": saved.formulation,
                "rationale": saved.rationale,
                "basis": saved.basis.value,
                "basis_ref": saved.basis_ref,
            },
        )
        return saved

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
        # Проверка proposed + запись — под блокировкой строки: второй
        # параллельный approve после ожидания видит approved и получает
        # прежний отказ по неверному статусу; переход и журнал не дублируются.
        decision = await self._require_decision_for_update(decision_id)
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
            details={"result": "approved"},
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

        Идемпотентность (G-B08): если решение уже передано (`sent` и далее),
        повторный вызов НЕ делает вызовов СОД и НЕ пишет переход/журнал —
        возвращает текущее состояние с `skipped=True` у обоих результатов.

        Гонка (MAJOR): решение читается `SELECT ... FOR UPDATE` в транзакции
        запроса. Параллельный `send` ждёт блокировку; после коммита первого
        он видит статус `sent` и уходит в идемпотентный `_already_sent` без
        K1, перехода и журнала. При отказе K1 статус остаётся `approved`:
        `sent` пишется только после `k1.status == OK`.

        K2 не влияет на статус решения: если после успешной K1 К2 вернул
        штатный отказ/очередь — `sent` фиксируется. Ошибка контура СОД на K2
        (нештатный отказ/транспорт) тоже не откатывает уже состоявшуюся
        передачу K1: она возвращается как `K2PushResult(status=failed)` с
        диагностикой, чтобы запись о K1 и переходе в `sent` не потерялись при
        коммите (иначе БД откатилась бы к `approved`, хотя СОД K1 уже получил).
        Повторная отправка K2 — штатный `/release-stages/{id}/sync`.
        """
        self._require_gip(user)
        decision = await self._require_decision_for_update(decision_id)
        if decision.status in (
            ManagementDecisionStatus.SENT,
            ManagementDecisionStatus.IMPLEMENTED,
            ManagementDecisionStatus.VERIFIED,
        ):
            return self._already_sent(decision)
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
            saved_plan = await self._plan_repo.save(plan)
            # repo.save() возвращает план без строк (merge по модели плана):
            # для передачи следа нужны строки, иначе trace пуст.
            saved_plan.items = plan.items
            plan = saved_plan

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
            saved_plan = await self._plan_repo.save(plan)
            saved_plan.items = plan.items
            plan = saved_plan
            decision = await self._decision_repo.save(decision)
            await self._record_transition(
                decision,
                from_status=ManagementDecisionStatus.APPROVED.value,
                to_status=ManagementDecisionStatus.SENT.value,
                actor_user_id=user.id,
                actor_role=user.role.value,
                reason=reason,
                details={
                    "result": "k1_ok",
                    "k1_status": k1.status.value,
                    "k1_external_ids": list(k1.external_ids),
                    "k1_call_key": k1.call_key,
                    "plan_id": str(plan.id),
                    "plan_version": plan.version,
                },
            )

        try:
            k2 = await self._sync_service.push_release_stage_calendar(
                decision.release_stage_id,
                decision=decision,
                plan=plan,
            )
        except SpineError as err:
            # K1 уже доставлен и переход sent записан этим же запросом:
            # не даём исключению K2 откатить транзакцию вместе с ним.
            k2 = K2PushResult(
                status=SpineCallStatus.FAILED,
                diagnostics=[f"К2 не выполнен: {err}"],
            )
        return k1, k2, decision

    @staticmethod
    def _already_sent(
        decision: ManagementDecision,
    ) -> tuple[K1PushResult, K2PushResult, ManagementDecision]:
        """Идемпотентный ответ повтора `send`: без вызовов и записей."""
        text = (
            "решение уже передано в СОД "
            f"(статус: {decision.status.value}); повторная передача не выполняется"
        )
        k1 = K1PushResult(
            status=SpineCallStatus.SKIPPED, skipped=True, diagnostics=[text]
        )
        k2 = K2PushResult(
            status=SpineCallStatus.SKIPPED, skipped=True, diagnostics=[text]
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
        # Блокировка решения: проверка sent + статуса плана и запись — под
        # одной блокировкой; параллельный вызов после ожидания видит
        # implemented и получает отказ по неверному статусу.
        decision = await self._require_decision_for_update(decision_id)
        if decision.status != ManagementDecisionStatus.SENT:
            raise ValueError("реализованным можно отметить только переданное")
        plan = await self._plan_repo.active_for_decision(decision.id)
        if plan is None or plan.status != ImplementationPlanStatus.SENT:
            raise ValueError(
                "нельзя принять реализацию без переданного плана реализации"
            )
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
            details={
                "result": "implemented",
                "plan_id": str(plan.id),
                "plan_version": plan.version,
            },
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
        decision = await self._require_decision_for_update(decision_id)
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
            details={"result": "verified"},
        )
        return saved

    async def get(self, decision_id: UUID) -> ManagementDecision | None:
        return await self._decision_repo.get(decision_id)

    # ------------------------------------------------------------------
    # Журнал
    # ------------------------------------------------------------------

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
        proposal_id: UUID | None = None,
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
                proposal_id=proposal_id,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                reason=text,
                from_status=from_status,
                to_status=to_status,
                details=details,
            )
        )

    async def _record_event(
        self,
        *,
        project_id: UUID,
        action: str,
        entity_type: str,
        entity_id: UUID,
        actor: User | None,
        reason: str | None = None,
        from_status: str | None = None,
        to_status: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Запись события изменения решения/плана (кто, когда, основание)."""
        if self._journal_repo is None:
            return
        text = (reason or "").strip() or None
        if text is not None and len(text) > _MAX_REASON:
            raise ValueError("основание — не более 2000 символов")
        await self._journal_repo.save(
            DecisionJournalEntry(
                project_id=project_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_user_id=actor.id if actor is not None else None,
                actor_role=actor.role.value if actor is not None else None,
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

    async def _require_decision_for_update(
        self, decision_id: UUID
    ) -> ManagementDecision:
        """Решение с блокировкой строки до конца транзакции запроса."""
        decision = await self._decision_repo.get_for_update(decision_id)
        if decision is None:
            raise ValueError(f"решение не найдено: {decision_id}")
        return decision

    async def _ensure_proposal_in_project(
        self, project_id: UUID, proposal_id: UUID
    ) -> None:
        """Предложение решений с таким id порождается данным проектом.

        Raises:
            ProposalNotFoundError: предложения нет среди предложений проекта
                (чужое/несуществующее/устаревшее) либо валидатор не подключён.
        """
        proposals = (
            await self._proposal_service.propose_decisions(project_id)
            if self._proposal_service is not None
            else []
        )
        if not any(p.id == proposal_id for p in proposals):
            raise ProposalNotFoundError(
                f"предложение решения {proposal_id} не найдено в проекте "
                f"{project_id}"
            )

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
