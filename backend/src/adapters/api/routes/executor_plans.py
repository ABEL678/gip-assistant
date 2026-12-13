"""Роуты планирования исполнителей по разделам.

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

Маршруты (все — под `AUTH_GUARDED` + `ROLE_GUARD`):

* `GET /api/projects/{project_id}/executor-plans?release_stage_id=…` — карточки
  разделов: объём К4, договорный срок К2, требуемое количество исполнителей,
  принятое решение и объяснение расчёта;
* `GET /api/projects/{project_id}/executor-plans/history?release_stage_id=…&project_section_id=…`
  — история решений по разделу (кто/когда/что было и что стало);
* `PUT /api/projects/{project_id}/executor-plans` — записать решение
  руководителя раздела (свои силы / субподряд) с проверкой суммы.

Почему адресация раздела — в query/теле, а не в path: изоляция проекта
(`enforce_ownership`) решает доступ по `project_id` из пути, а новый
path-параметр-идентификатор потребовал бы собственной ветки гварда
(сторожевой тест `test_route_access_guards.py`). Права на раздел проверяет
домен (`SectionExecutorPlanService._visible_sections`) — по действующим
привязкам `project_members` + `project_member_sections`.

Отказы:

* `404` — этап/раздел не найден в этом проекте (и «чужой» неотличим от
  «нет», как во всех роутах проекта);
* `403` — актор не ГИП и не руководитель этого раздела;
* `409` — сумма своих сил и субподряда больше объёма, объём неизвестен
  (нет К4 по разделу) или решения ещё не было (история).
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    NOT_FOUND_DETAIL,
    ROLE_GUARD,
)
from backend.src.adapters.api.dependencies import (
    CurrentUserDep,
    SectionExecutorPlanServiceDep,
)
from backend.src.application.dto.executor_plan import (
    ExecutorDemandRead,
    SectionExecutorDecisionRead,
    SectionExecutorPlanHistoryRead,
    SectionExecutorPlanRead,
    SectionExecutorPlanUpdate,
)
from backend.src.domain.services.section_executor_plan_service import (
    PlanNotFoundError,
    SectionNotFoundError,
    SectionPlanCard,
    StageNotFoundError,
)
from backend.src.domain.value_objects.executor_demand import (
    ExecutorPlanDeniedError,
    HoursPerDayOutOfRangeError,
    NegativeHoursError,
    RequiredExecutorsOutOfRangeError,
    SplitExceedsVolumeError,
    VolumeNotAvailableError,
)

router = APIRouter(
    prefix="/api/projects",
    tags=["executor-plans"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


def _not_found(detail: str = NOT_FOUND_DETAIL) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail
    )


def _card(card: SectionPlanCard, stage_id: UUID) -> SectionExecutorPlanRead:
    """Карточка домена → ответ API (числа + объяснение, без пересчёта)."""
    demand = card.demand
    decision = None
    if card.plan is not None and card.plan.id is not None:
        decision = SectionExecutorDecisionRead(
            id=card.plan.id,
            own_hours=card.plan.own_hours,
            subcontract_hours=card.plan.subcontract_hours,
            norm_hours_volume=card.plan.norm_hours_volume,
            unassigned_hours=card.plan.unassigned_hours,
            required_executors=card.plan.required_executors,
            decided_by=card.plan.decided_by,
            decided_at=card.plan.decided_at,
        )
    return SectionExecutorPlanRead(
        release_stage_id=stage_id,
        project_section_id=card.section.id,
        section_code=card.section.code,
        section_name=card.section.name,
        section_order=card.section.order,
        demand=ExecutorDemandRead(
            state=demand.state,
            reason=demand.reason,
            reason_text=demand.reason_text,
            norm_hours_total=demand.norm_hours_total,
            norm_hours_accepted=demand.norm_hours_accepted,
            norm_hours_remaining=demand.norm_hours_remaining,
            working_days=demand.working_days,
            hours_per_day=demand.hours_per_day,
            available_hours=demand.available_hours,
            required_executors=demand.required_executors,
            planned_start_date=demand.planned_start_date,
            planned_end_date=demand.planned_end_date,
            counted_from=demand.counted_from,
            contract_working_days=demand.contract_working_days,
            overdue_working_days=demand.overdue_working_days,
        ),
        decision=decision,
        own_executors=card.own_executors,
        subcontract_executors=card.subcontract_executors,
        forecast_acceptance_date=card.forecast_acceptance_date,
        can_edit=card.can_edit,
        explanation=card.explanation,
    )


def _cards(
    stage_id: UUID, cards: list[SectionPlanCard]
) -> list[SectionExecutorPlanRead]:
    """Собрать ответы с одним и тем же `release_stage_id` (id из запроса)."""
    return [_card(card, stage_id) for card in cards]


@router.get(
    "/{project_id}/executor-plans",
    response_model=list[SectionExecutorPlanRead],
    summary="Планирование исполнителей по разделам этапа",
)
async def list_executor_plans(
    project_id: UUID,
    service: SectionExecutorPlanServiceDep,
    current_user: CurrentUserDep,
    release_stage_id: UUID = Query(
        ..., description="Релиз-этап договора (К2): его сроки — сроки работ"
    ),
) -> list[SectionExecutorPlanRead]:
    """Карточки разделов: объём, срок, расчёт людей и решение руководителя."""
    try:
        cards = await service.list_cards(
            project_id=project_id,
            release_stage_id=release_stage_id,
            actor=current_user,
        )
    except StageNotFoundError as err:
        raise _not_found() from err
    except ExecutorPlanDeniedError as err:
        raise _forbidden(str(err)) from err
    return _cards(release_stage_id, cards)


@router.get(
    "/{project_id}/executor-plans/history",
    response_model=list[SectionExecutorPlanHistoryRead],
    summary="История решений по исполнителям раздела",
)
async def list_executor_plan_history(
    project_id: UUID,
    service: SectionExecutorPlanServiceDep,
    current_user: CurrentUserDep,
    release_stage_id: UUID = Query(..., description="Релиз-этап договора"),
    project_section_id: UUID = Query(..., description="Раздел проекта"),
) -> list[SectionExecutorPlanHistoryRead]:
    """Кто, когда и что менял в решении по разделу."""
    try:
        entries = await service.list_history(
            project_id=project_id,
            release_stage_id=release_stage_id,
            project_section_id=project_section_id,
            actor=current_user,
        )
    except (StageNotFoundError, SectionNotFoundError, PlanNotFoundError) as err:
        raise _not_found() from err
    except ExecutorPlanDeniedError as err:
        raise _forbidden(str(err)) from err
    return [
        SectionExecutorPlanHistoryRead(
            id=entry.id,
            action=entry.action,
            old_own_hours=entry.old_own_hours,
            old_subcontract_hours=entry.old_subcontract_hours,
            new_own_hours=entry.new_own_hours,
            new_subcontract_hours=entry.new_subcontract_hours,
            norm_hours_volume=entry.norm_hours_volume,
            changed_by=entry.changed_by,
            changed_at=entry.changed_at,
        )
        for entry in entries
        if entry.id is not None
    ]


@router.put(
    "/{project_id}/executor-plans",
    response_model=SectionExecutorPlanRead,
    summary="Решение руководителя раздела: свои силы и субподряд",
)
async def save_executor_plan(
    project_id: UUID,
    payload: SectionExecutorPlanUpdate,
    service: SectionExecutorPlanServiceDep,
    current_user: CurrentUserDep,
) -> SectionExecutorPlanRead:
    """Записать решение с проверкой «свои силы + субподряд ≤ объём».

    `409` при превышении объёма, при неизвестном объёме (нет К4 по разделу) и
    при отрицательных часах (причина — именно отрицательное значение, а не
    «сумма больше объёма»). `422` — норма рабочего дня вне 1..24 ч или расчёт
    дающий больше исполнителей, чем допустимо (снимок `smallint`); `403` —
    раздел не руководителя этого актора, либо норму рабочего дня пытается
    задать не ГИП проекта.
    """
    try:
        card = await service.decide(
            project_id=project_id,
            release_stage_id=payload.release_stage_id,
            project_section_id=payload.project_section_id,
            own_hours=payload.own_hours,
            subcontract_hours=payload.subcontract_hours,
            actor=current_user,
            hours_per_day=payload.hours_per_day,
        )
    except (StageNotFoundError, SectionNotFoundError) as err:
        raise _not_found() from err
    except ExecutorPlanDeniedError as err:
        raise _forbidden(str(err)) from err
    except (HoursPerDayOutOfRangeError, RequiredExecutorsOutOfRangeError) as err:
        raise _unprocessable(str(err)) from err
    except (
        SplitExceedsVolumeError,
        NegativeHoursError,
        VolumeNotAvailableError,
    ) as err:
        raise _conflict(str(err)) from err
    cards = _cards(payload.release_stage_id, [card])
    return cards[0]


