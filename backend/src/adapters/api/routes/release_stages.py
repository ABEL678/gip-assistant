"""Роуты чтения релиз-этапа и привязки RFI (шаг 5.3).

Чтение — `get_current_user` (любой аутентифицированный); привязка RFI —
действие ГИПа или администратора (403 иначе; роль, а не легаси-флаг, R2.x).
Расчёта прогноза нет: прогноз приёмки — факт СОД (К4), в тексте UI подписан
источником.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.src.adapters.api.access import AUTH_GUARDED, require_gip_or_admin
from backend.src.adapters.api.dependencies import (
    BacklogItemRfiLinkServiceDep,
    CurrentUserDep,
    CycleReviewServiceDep,
    ManagementDecisionRepoDep,
    ReleaseStageRepoDep,
    ReleaseStageViewServiceDep,
    TaskRepoDep,
)
from backend.src.application.dto.decision import DecisionRead
from backend.src.application.dto.management_decision import ManagementDecisionRead
from backend.src.application.dto.release_stage import (
    BacklogItemOverviewRead,
    ReleaseStageMilestoneRead,
    ReleaseStageOverviewRead,
)
from backend.src.application.dto.root_cause import (
    CorrectiveActionRead,
    CoverageFactsRead,
    CycleReviewRead,
    K4FactsRead,
    OutcomeFactsRead,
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
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.services.cycle_review_service import (
    CycleReviewNotFoundError,
)
from backend.src.domain.services.presentation_statuses import (
    parse_presentation_statuses,
)
from backend.src.domain.value_objects.enums import UnknownStageError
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
    "/release-stages/{release_stage_id}/cycle-review",
    response_model=CycleReviewRead,
    summary="Разбор цикла (PDCA Check): факты К3/К4/К5 и действия этапа",
)
async def get_cycle_review(
    release_stage_id: UUID,
    user: CurrentUserDep,
    review_service: CycleReviewServiceDep,
) -> CycleReviewRead:
    """«Check» разбора цикла — только факты, ничего не пишется.

    Отсутствие данных не выдумывается (DOMAIN §4.4.1): пустые снимки К4 и
    отчёт о покрытии К3 приходят как `null`, агрегаты протоколов — нулями,
    а `diagnostics` перечисляет, чего именно не пришло. 404 — этапа нет
    (или он в чужом проекте: решает гвард изоляции).
    """
    try:
        view = await review_service.review(release_stage_id)
    except CycleReviewNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(err)
        ) from err
    return CycleReviewRead(
        release_stage_id=view.release_stage_id,
        project_id=view.project_id,
        k4=(
            K4FactsRead.model_validate(view.k4, from_attributes=True)
            if view.k4 is not None
            else None
        ),
        coverage=(
            CoverageFactsRead.model_validate(
                view.coverage, from_attributes=True
            )
            if view.coverage is not None
            else None
        ),
        outcomes=OutcomeFactsRead.model_validate(
            view.outcomes, from_attributes=True
        ),
        corrective_actions=[
            CorrectiveActionRead.model_validate(item, from_attributes=True)
            for item in view.corrective_actions
        ],
        diagnostics=list(view.diagnostics),
    )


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
