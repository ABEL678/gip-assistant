"""Роуты чтения релиз-этапа и привязки RFI (шаг 5.3) + контур решений (G-B08).

Чтение — `get_current_user` (любой аутентифицированный); привязка RFI —
действие ГИПа или администратора (403 иначе; роль, а не легаси-флаг, R2.x).
Расчёта прогноза нет: прогноз приёмки — факт СОД (К4), в тексте UI подписан
источником.

G-B08 (полный API-контур ManagementDecision + ImplementationPlan):
* черновик решения создаёт и правит участник проекта с правом записи
  (`Operation.CREATE`/`UPDATE` по матрице; OBSERVER → 403) — всегда
  `proposed`, утверждение отдельным действием только ГИП/ADMIN;
* план реализации и его строки ведёт только ГИП/ADMIN: план создаётся у
  утверждённого решения, правится до передачи (`approved`, план
  `draft`/`ready`);
* роутер под `AUTH_GUARDED`; запись — точечными гейтами в обработчиках
  (`require_operation` / `require_gip_or_admin`), как и остальные мутации
  этого роутера (см. `ROUTERS_WITHOUT_ROLE_GUARD`).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    require_gip_or_admin,
    require_operation,
)
from backend.src.adapters.api.dependencies import (
    BacklogItemRfiLinkServiceDep,
    CurrentUserDep,
    DecisionJournalRepoDep,
    ManagementDecisionRepoDep,
    ManagementDecisionServiceDep,
    ReleaseStageRepoDep,
    ReleaseStageViewServiceDep,
    TaskRepoDep,
)
from backend.src.application.dto.decision import DecisionRead
from backend.src.application.dto.decision_journal import (
    ManagementDecisionTransitionRead,
)
from backend.src.application.dto.management_decision import (
    ImplementationPlanCreateIn,
    ImplementationPlanItemCreate,
    ImplementationPlanItemRead,
    ImplementationPlanItemUpdate,
    ImplementationPlanRead,
    ImplementationPlanReadyIn,
    ImplementationPlanUpdateIn,
    ManagementDecisionCreateIn,
    ManagementDecisionRead,
    ManagementDecisionUpdateIn,
)
from backend.src.application.dto.release_stage import (
    BacklogItemOverviewRead,
    ReleaseStageMilestoneRead,
    ReleaseStageOverviewRead,
)
from backend.src.application.dto.spine import ReleaseStageRead
from backend.src.application.dto.spine_pull import (
    BacklogItemRfiLinkCreate,
    BacklogItemRfiLinkRead,
    PresentationDocumentStatusRead,
    PresentationOutcomeRead,
    PresentationSetStatusRead,
    StageProgressRead,
)
from backend.src.domain.entities.decision_journal import (
    ENTITY_MANAGEMENT_DECISION,
)
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.services.management_decision_service import (
    DecisionConflictError,
    PlanNotFoundError,
)
from backend.src.domain.services.presentation_statuses import (
    parse_presentation_statuses,
)
from backend.src.domain.services.proposal_errors import (
    ProposalConflictError,
    ProposalNotFoundError,
)
from backend.src.domain.value_objects.enums import ManagementDecisionStatus, UnknownStageError
from backend.src.domain.value_objects.permissions import Operation
from backend.src.domain.value_objects.release_stage_overview import (
    BacklogItemOverview,
    ReleaseStageOverview,
    RfiLinkView,
)

router = APIRouter(
    prefix="/api",
    tags=["release-stages"],
    dependencies=AUTH_GUARDED,
)


def _rfi_link_read(view: RfiLinkView) -> BacklogItemRfiLinkRead:
    link = view.link
    task = view.task
    due = None
    state = None
    if task is not None:
        due = task.rfi_due_date or task.deadline
        state = task.rfi_state
    return BacklogItemRfiLinkRead(
        id=link.id,
        backlog_item_id=link.backlog_item_id,
        rfi_task_id=link.rfi_task_id,
        sla_type=link.sla_type,
        affects_forecast=link.affects_forecast,
        impact_days=link.impact_days,
        rfi_due_date=due,
        rfi_state=state,
        is_overdue=view.is_overdue,
    )


def _item_read(row: BacklogItemOverview) -> BacklogItemOverviewRead:
    item = row.item
    return BacklogItemOverviewRead(
        id=item.id,
        formulation=item.formulation,
        section_code=item.section_code,
        estimate_norm_hours=Decimal(str(item.estimate_norm_hours)),
        priority=item.priority,
        order_index=item.order_index,
        state=item.state,
        external_id=row.external_id,
        increment_external_id=row.increment_external_id,
        increment_status=row.increment_status,
        presentation_outcome=row.outcome,
        remarks_count=row.remarks_count,
        rfi_links=[_rfi_link_read(link) for link in row.rfi_links],
        rfi_sla_overdue=row.overdue_rfi,
    )


def _decision_ref(action: dict[str, Any]) -> UUID | None:
    raw = action.get("object_id")
    if not raw:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None


def _presentation_statuses(
    outcome: PresentationOutcome,
) -> tuple[list[PresentationDocumentStatusRead], PresentationSetStatusRead | None]:
    """Статусы А/В/С и состояние комплекта/тома из сохранённой строки протокола.

    Источник — `raw` (тело протокола как пришло от СОД): разбор тот же, что на
    приёме, поэтому интерфейс и приём не расходятся. Статус комплекта **не
    пересчитывается**: наихудший считает СОД и присылает готовым. Статусов нет —
    пустой перечень, а не «А»: молчание источника не выдаётся за согласование.
    """
    raw = outcome.raw if isinstance(outcome.raw, dict) else {}
    statuses = parse_presentation_statuses(raw)
    documents = [
        PresentationDocumentStatusRead(
            status=doc.status,
            raw_status=doc.raw_status,
            external_id=doc.external_id,
            title=doc.title,
            field=doc.field,
            recognized=doc.recognized,
        )
        for doc in statuses.documents
    ]
    set_status = (
        None
        if statuses.set_status is None
        else PresentationSetStatusRead(
            state=statuses.set_status.state,
            raw_state=statuses.set_status.raw_state,
            field=statuses.set_status.field,
            scope=statuses.set_status.scope,
            recognized=statuses.set_status.recognized,
        )
    )
    return documents, set_status


def _outcome_read(
    outcome: PresentationOutcome,
    protocol_decisions: dict[str, Any],
    protocol_task_counts: dict[str, int],
) -> PresentationOutcomeRead:
    dto = PresentationOutcomeRead.model_validate(outcome)
    # Решение — из реестра по external_id протокола (не из remark_actions
    # строки): новая версия протокола действий не хранит.
    decision = protocol_decisions.get(outcome.external_id)
    tasks = protocol_task_counts.get(outcome.external_id, 0)
    document_statuses, set_status = _presentation_statuses(outcome)
    return dto.model_copy(
        update={
            "decision": (
                DecisionRead.model_validate(decision)
                if decision is not None
                else None
            ),
            "created_tasks": tasks,
            "document_statuses": document_statuses,
            "set_status": set_status,
        }
    )


def _overview_read(overview: ReleaseStageOverview) -> ReleaseStageOverviewRead:
    latest_k4 = (
        StageProgressRead.model_validate(overview.latest_k4)
        if overview.latest_k4 is not None
        else None
    )
    protocol_decisions = dict(overview.presentation_decisions)
    protocol_task_counts = dict(overview.presentation_task_counts)
    return ReleaseStageOverviewRead(
        stage=ReleaseStageRead.model_validate(overview.stage),
        milestones=[
            ReleaseStageMilestoneRead.model_validate(m)
            for m in overview.milestones
        ],
        backlog_items=[_item_read(row) for row in overview.items],
        progress=[
            StageProgressRead.model_validate(row) for row in overview.progress
        ],
        latest_k4=latest_k4,
        presentations=[
            _outcome_read(
                outcome, protocol_decisions, protocol_task_counts
            )
            for outcome in overview.outcomes
        ],
        decisions=[
            DecisionRead.model_validate(d) for d in overview.decisions
        ],
        rfi_links=[_rfi_link_read(row) for row in _rfi_views(overview)],
        diagnostics=list(overview.diagnostics),
        generated_at=(
            latest_k4.forecast_generated_at
            if latest_k4 is not None
            else None
        ),
    )


def _rfi_views(overview: ReleaseStageOverview) -> list[RfiLinkView]:
    """Плоский список SLA-зависимостей этапа (для блока RFI-SLA)."""
    views: list[RfiLinkView] = []
    for row in overview.items:
        views.extend(row.rfi_links)
    return views


@router.get(
    "/release-stages",
    response_model=list[ReleaseStageRead],
    summary="Релиз-этапы проекта (JWT)",
)
async def list_release_stages(
    user: CurrentUserDep,
    stage_repo: ReleaseStageRepoDep,
    project_id: UUID = Query(..., description="UUID проекта"),
) -> list[ReleaseStageRead]:
    stages = await stage_repo.list_by_project(project_id)
    return [ReleaseStageRead.model_validate(stage) for stage in stages]


@router.get(
    "/release-stages/{stage_id}/overview",
    response_model=ReleaseStageOverviewRead,
    summary="Обзор этапа: вехи, элементы, факты К3/К4/К5, решения (JWT)",
)
async def get_release_stage_overview(
    stage_id: UUID,
    user: CurrentUserDep,
    view_service: ReleaseStageViewServiceDep,
) -> ReleaseStageOverviewRead:
    """Обзор этапа; отказ домена чтения — 404, дефект стадии — 409.

    `UnknownStageError` перехватывается **до** широкого `except ValueError`:
    раньше он наследовал `ValueError`, и дефект строки БД (`EP` в
    `release_stages.stage`) выдавался за «этапа нет» — 404 (аудит Г12, M1/S-2).
    Теперь причина дефекта отличается от отсутствия объекта: 409 от общего
    обработчика (`errors.py::_unknown_stage`), 404 — только «не найден».
    """
    try:
        overview = await view_service.build_overview(stage_id)
    except UnknownStageError:
        # Страховка на случай, если класс снова станет `ValueError`-наследником:
        # дефект данных не должен превращаться в «объекта нет».
        raise
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    return _overview_read(overview)


@router.get(
    "/management-decisions",
    response_model=list[ManagementDecisionRead],
    summary="Решения этапа для панели «Решения» (JWT)",
)
async def list_management_decisions(
    user: CurrentUserDep,
    decision_repo: ManagementDecisionRepoDep,
    release_stage_id: UUID = Query(..., description="UUID релиз-этапа"),
) -> list[ManagementDecisionRead]:
    decisions = await decision_repo.list_by_stage(release_stage_id)
    return [
        ManagementDecisionRead.model_validate(decision)
        for decision in decisions
    ]


@router.get(
    "/management-decisions/{decision_id}",
    response_model=ManagementDecisionRead,
    summary="Карточка решения этапа (JWT)",
)
async def get_management_decision(
    decision_id: UUID,
    user: CurrentUserDep,
    decision_repo: ManagementDecisionRepoDep,
) -> ManagementDecisionRead:
    decision = await decision_repo.get(decision_id)
    if decision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"ManagementDecision {decision_id} not found",
        )
    return ManagementDecisionRead.model_validate(decision)


@router.get(
    "/management-decisions/{decision_id}/transitions",
    response_model=list[ManagementDecisionTransitionRead],
    summary="История переходов решения (кто/когда/из какого статуса/в какой)",
)
async def list_management_decision_transitions(
    decision_id: UUID,
    journal_repo: DecisionJournalRepoDep,
) -> list[ManagementDecisionTransitionRead]:
    entries = await journal_repo.list_transitions(
        entity_type=ENTITY_MANAGEMENT_DECISION,
        entity_id=decision_id,
    )
    return [
        ManagementDecisionTransitionRead.from_entry(entry)
        for entry in entries
    ]


@router.post(
    "/backlog-items/{item_id}/rfi-links",
    response_model=BacklogItemRfiLinkRead,
    summary="Привязать RFI как SLA-зависимость элемента (ГИП)",
)
async def create_backlog_item_rfi_link(
    item_id: UUID,
    payload: BacklogItemRfiLinkCreate,
    user: CurrentUserDep,
    link_service: BacklogItemRfiLinkServiceDep,
    task_repo: TaskRepoDep,
) -> BacklogItemRfiLinkRead:
    require_gip_or_admin(user)
    try:
        link = await link_service.create(
            item_id,
            payload.rfi_task_id,
            sla_type=payload.sla_type,
            affects_forecast=payload.affects_forecast,
            impact_days=payload.impact_days,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
        ) from err
    task = await task_repo.get_by_id(link.rfi_task_id)
    due = None
    if task is not None:
        due = task.rfi_due_date or task.deadline
    return BacklogItemRfiLinkRead(
        id=link.id,
        backlog_item_id=link.backlog_item_id,
        rfi_task_id=link.rfi_task_id,
        sla_type=link.sla_type,
        affects_forecast=link.affects_forecast,
        impact_days=link.impact_days,
        rfi_due_date=due,
        rfi_state=task.rfi_state if task is not None else None,
        is_overdue=False,
    )


# ---------- G-B08: полный API-контур ManagementDecision + ImplementationPlan ----


def _conflict(err: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail=str(err)
    )


def _bad_request(err: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)
    )


def _not_found(detail: str = "Объект не найден") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=detail
    )


async def _decision_in_project(
    service, project_id: UUID, decision_id: UUID
):
    """Решение проекта или 404: чужой проект/решение неразличимы (IDOR)."""
    decision = await service.get(decision_id)
    if decision is None or decision.project_id != project_id:
        raise _not_found(f"ManagementDecision {decision_id} not found")
    return decision


async def _plan_in_project(
    service, project_id: UUID, plan_id: UUID
):
    """План проекта (через своё решение) или 404."""
    plan = await service.get_plan(plan_id)
    if plan is None:
        raise _not_found(f"ImplementationPlan {plan_id} not found")
    decision = await service.get(plan.management_decision_id)
    if decision is None or decision.project_id != project_id:
        raise _not_found(f"ImplementationPlan {plan_id} not found")
    return plan


@router.post(
    "/projects/{project_id}/management-decisions",
    response_model=ManagementDecisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать черновик решения (proposed) — участник с правом записи",
)
async def create_management_decision(
    project_id: UUID,
    payload: ManagementDecisionCreateIn,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ManagementDecisionRead:
    """HTTP-создание черновика (G-B08).

    Всегда `proposed`: статус телом не принимается, утверждение — отдельное
    действие ГИПа (`POST /api/management-decisions/{id}/approve`). Роль —
    по матрице (`CREATE`), `OBSERVER` → 403. Отклонённое предложение-источник
    (`proposal_id`) → 409; предложение не из этого проекта / не существует →
    404 (след «из предложения» не подделывается).
    """
    require_operation(user, Operation.CREATE)
    try:
        decision = await service.create_decision(
            project_id=project_id,
            release_stage_id=payload.release_stage_id,
            formulation=payload.formulation,
            basis=payload.basis,
            basis_ref=payload.basis_ref,
            rationale=payload.rationale,
            proposal_id=payload.proposal_id,
            created_by=user.id,
            actor_role=user.role.value,
            reason=payload.reason,
        )
    except ProposalConflictError as err:
        raise _conflict(err) from err
    except ProposalNotFoundError as err:
        raise _not_found(str(err)) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.get(
    "/projects/{project_id}/management-decisions",
    response_model=list[ManagementDecisionRead],
    summary="Решения проекта (новые первыми; фильтры status/release_stage_id)",
)
async def list_project_management_decisions(
    project_id: UUID,
    user: CurrentUserDep,
    decision_repo: ManagementDecisionRepoDep,
    status_filter: ManagementDecisionStatus | None = Query(
        default=None, alias="status"
    ),
    release_stage_id: UUID | None = Query(default=None),
) -> list[ManagementDecisionRead]:
    decisions = await decision_repo.list_by_project(project_id)
    if release_stage_id is not None:
        decisions = [
            d for d in decisions if d.release_stage_id == release_stage_id
        ]
    if status_filter is not None:
        decisions = [d for d in decisions if d.status == status_filter]
    return [
        ManagementDecisionRead.model_validate(decision)
        for decision in decisions
    ]


@router.patch(
    "/projects/{project_id}/management-decisions/{decision_id}",
    response_model=ManagementDecisionRead,
    summary="Править черновик решения (только proposed)",
)
async def update_management_decision_draft(
    project_id: UUID,
    decision_id: UUID,
    payload: ManagementDecisionUpdateIn,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ManagementDecisionRead:
    require_operation(user, Operation.UPDATE)
    await _decision_in_project(service, project_id, decision_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    try:
        decision = await service.update_decision_draft(
            decision_id,
            actor=user,
            changes=changes,
            reason=payload.reason,
        )
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ManagementDecisionRead.model_validate(decision)


@router.post(
    "/projects/{project_id}/management-decisions/{decision_id}/implementation-plans",
    response_model=ImplementationPlanRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать версию плана реализации утверждённого решения (ГИП)",
)
async def create_implementation_plan(
    project_id: UUID,
    decision_id: UUID,
    payload: ImplementationPlanCreateIn,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ImplementationPlanRead:
    require_gip_or_admin(user)
    await _decision_in_project(service, project_id, decision_id)
    try:
        plan = await service.create_plan(
            decision_id,
            payload_version=payload.payload_version,
            actor=user,
            reason=payload.reason,
        )
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ImplementationPlanRead.model_validate(plan)


@router.get(
    "/projects/{project_id}/management-decisions/{decision_id}/implementation-plans",
    response_model=list[ImplementationPlanRead],
    summary="Версии плана реализации решения (новые первыми)",
)
async def list_implementation_plans(
    project_id: UUID,
    decision_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> list[ImplementationPlanRead]:
    await _decision_in_project(service, project_id, decision_id)
    plans = await service.list_plans(decision_id)
    return [ImplementationPlanRead.model_validate(p) for p in plans]


@router.get(
    "/projects/{project_id}/implementation-plans/{plan_id}",
    response_model=ImplementationPlanRead,
    summary="План реализации со строками (след решения)",
)
async def get_implementation_plan(
    project_id: UUID,
    plan_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ImplementationPlanRead:
    plan = await _plan_in_project(service, project_id, plan_id)
    return ImplementationPlanRead.model_validate(plan)


@router.patch(
    "/projects/{project_id}/implementation-plans/{plan_id}",
    response_model=ImplementationPlanRead,
    summary="Править черновик плана реализации (до передачи, ГИП)",
)
async def update_implementation_plan(
    project_id: UUID,
    plan_id: UUID,
    payload: ImplementationPlanUpdateIn,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ImplementationPlanRead:
    require_gip_or_admin(user)
    await _plan_in_project(service, project_id, plan_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    try:
        plan = await service.update_plan(
            plan_id, changes=changes, actor=user, reason=payload.reason
        )
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ImplementationPlanRead.model_validate(plan)


@router.post(
    "/projects/{project_id}/implementation-plans/{plan_id}/ready",
    response_model=ImplementationPlanRead,
    summary="Объявить план готовым к передаче (draft → ready, ГИП)",
)
async def mark_implementation_plan_ready(
    project_id: UUID,
    plan_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
    payload: ImplementationPlanReadyIn | None = None,
) -> ImplementationPlanRead:
    require_gip_or_admin(user)
    await _plan_in_project(service, project_id, plan_id)
    try:
        plan = await service.mark_plan_ready(
            plan_id,
            actor=user,
            reason=payload.reason if payload is not None else None,
        )
    except PlanNotFoundError as err:
        raise _not_found(str(err)) from err
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ImplementationPlanRead.model_validate(plan)


@router.post(
    "/projects/{project_id}/implementation-plans/{plan_id}/items",
    response_model=ImplementationPlanItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить строку следа: элемент состава, план-период, часы, DoD (ГИП)",
)
async def add_implementation_plan_item(
    project_id: UUID,
    plan_id: UUID,
    payload: ImplementationPlanItemCreate,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ImplementationPlanItemRead:
    require_gip_or_admin(user)
    await _plan_in_project(service, project_id, plan_id)
    try:
        item = await service.add_plan_item(
            plan_id,
            backlog_item_id=payload.backlog_item_id,
            plan_start_date=payload.plan_start_date,
            plan_end_date=payload.plan_end_date,
            man_hours=payload.man_hours,
            dod_criteria=payload.dod_criteria,
            priority=payload.priority,
            order_index=payload.order_index,
            actor=user,
            reason=payload.reason,
        )
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ImplementationPlanItemRead.model_validate(item)


@router.patch(
    "/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}",
    response_model=ImplementationPlanItemRead,
    summary="Править строку плана реализации (до передачи, ГИП)",
)
async def update_implementation_plan_item(
    project_id: UUID,
    plan_id: UUID,
    item_id: UUID,
    payload: ImplementationPlanItemUpdate,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
) -> ImplementationPlanItemRead:
    require_gip_or_admin(user)
    await _plan_in_project(service, project_id, plan_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    try:
        item = await service.update_plan_item(
            plan_id,
            item_id,
            changes=changes,
            actor=user,
            reason=payload.reason,
        )
    except PlanNotFoundError as err:
        raise _not_found(str(err)) from err
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
    return ImplementationPlanItemRead.model_validate(item)


@router.delete(
    "/projects/{project_id}/implementation-plans/{plan_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить строку плана реализации (до передачи, ГИП)",
)
async def remove_implementation_plan_item(
    project_id: UUID,
    plan_id: UUID,
    item_id: UUID,
    user: CurrentUserDep,
    service: ManagementDecisionServiceDep,
    reason: str | None = Query(default=None, max_length=2000),
) -> None:
    require_gip_or_admin(user)
    await _plan_in_project(service, project_id, plan_id)
    try:
        await service.remove_plan_item(
            plan_id, item_id, actor=user, reason=reason
        )
    except PlanNotFoundError as err:
        raise _not_found(str(err)) from err
    except DecisionConflictError as err:
        raise _conflict(err) from err
    except ValueError as err:
        raise _bad_request(err) from err
