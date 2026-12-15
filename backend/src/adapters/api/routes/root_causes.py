"""Роуты дерева причин и корректирующих действий (пакет 2 методик).

GET  /api/projects/{project_id}/root-causes          — дерево факта-источника
POST /api/projects/{project_id}/root-causes          — добавить причину (ГИП)
POST /api/root-causes/{node_id}/mark-root            — пометить корневую причину
GET  /api/projects/{project_id}/corrective-actions   — корректирующие действия
POST /api/projects/{project_id}/corrective-actions   — создать действие
POST /api/corrective-actions/{action_id}/approve     — утвердить (черновик Goal/Task)
POST /api/corrective-actions/{action_id}/reject      — отклонить
POST /api/corrective-actions/{action_id}/complete    — завершить

Все маршруты — под `AUTH_GUARDED` + `ROLE_GUARD`. 404 — объекта нет или он в
чужом проекте (решает гвард изоляции, fail-closed); 422 — нарушен инвариант
домена (глубина, лист/уникальность корневой причины, якорь действия, переход
состояния).
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.src.adapters.api.access import AUTH_GUARDED, ROLE_GUARD
from backend.src.adapters.api.dependencies import (
    CorrectiveActionServiceDep,
    CurrentUserDep,
    RootCauseServiceDep,
)
from backend.src.application.dto.root_cause import (
    CorrectiveActionApprove,
    CorrectiveActionCreate,
    CorrectiveActionRead,
    RootCauseNodeCreate,
    RootCauseNodeRead,
    RootCauseTreeRead,
)
from backend.src.domain.entities.corrective_action import (
    CorrectiveActionInvariantError,
)
from backend.src.domain.entities.root_cause import RootCauseInvariantError
from backend.src.domain.services.corrective_action_service import (
    CorrectiveActionNotFoundError,
)
from backend.src.domain.services.root_cause_service import (
    RootCauseNotFoundError,
    RootCauseTree,
)
from backend.src.domain.value_objects.enums import CauseSourceType

router = APIRouter(
    prefix="/api",
    tags=["management-methods"],
    dependencies=[*AUTH_GUARDED, *ROLE_GUARD],
)


def _tree_read(tree: RootCauseTree) -> RootCauseTreeRead:
    return RootCauseTreeRead(
        project_id=tree.project_id,
        source_type=tree.source_type,
        source_id=tree.source_id,
        source_key=tree.source_key,
        nodes=[
            RootCauseNodeRead.model_validate(node, from_attributes=True)
            for node in tree.nodes
        ],
    )


@router.get(
    "/projects/{project_id}/root-causes",
    response_model=RootCauseTreeRead,
    summary="Дерево причин факта-источника",
)
async def list_root_causes(
    project_id: UUID,
    service: RootCauseServiceDep,
    source_type: CauseSourceType = Query(..., description="Тип факта-источника"),
    source_id: UUID = Query(..., description="UUID факта-источника"),
    source_key: str | None = Query(
        default=None, description="external_id замечания в протоколе"
    ),
) -> RootCauseTreeRead:
    """Узлы дерева причин одного факта («5 почему» / Исикава — одно дерево)."""
    tree = await service.list_tree(
        project_id, source_type, source_id, source_key
    )
    return _tree_read(tree)


@router.post(
    "/projects/{project_id}/root-causes",
    response_model=RootCauseNodeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить причину в дерево факта (ГИП)",
)
async def create_root_cause(
    project_id: UUID,
    payload: RootCauseNodeCreate,
    user: CurrentUserDep,
    service: RootCauseServiceDep,
) -> RootCauseNodeRead:
    """Формулировку даёт ГИП; структуру, глубину и категории — система.

    422 — пустая/длинная формулировка, неизвестный или чужой факт-источник,
    родитель из другого дерева, предел глубины (8).
    """
    try:
        node = await service.add_node(
            project_id,
            payload.source_type,
            payload.source_id,
            payload.text,
            source_key=payload.source_key,
            parent_id=payload.parent_id,
            category=payload.category,
            created_by=user.id,
        )
    except RootCauseInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return RootCauseNodeRead.model_validate(node, from_attributes=True)


@router.post(
    "/root-causes/{node_id}/mark-root",
    response_model=RootCauseTreeRead,
    summary="Пометить корневую причину (только лист, одна на дерево)",
)
async def mark_root_cause(
    node_id: UUID,
    service: RootCauseServiceDep,
) -> RootCauseTreeRead:
    """Корневая причина — только лист; прежняя пометка снимается.

    404 — узла нет (или он в чужом проекте: решает гвард изоляции);
    422 — у узла есть дочерние причины.
    """
    try:
        tree = await service.mark_root_cause(node_id)
    except RootCauseNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"RootCauseNode {node_id} not found",
        ) from err
    except RootCauseInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return _tree_read(tree)


@router.get(
    "/projects/{project_id}/corrective-actions",
    response_model=list[CorrectiveActionRead],
    summary="Корректирующие действия проекта",
)
async def list_corrective_actions(
    project_id: UUID,
    service: CorrectiveActionServiceDep,
) -> list[CorrectiveActionRead]:
    actions = await service.list_actions(project_id)
    return [
        CorrectiveActionRead.model_validate(item, from_attributes=True)
        for item in actions
    ]


@router.post(
    "/projects/{project_id}/corrective-actions",
    response_model=CorrectiveActionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать корректирующее действие (якорь: причина или этап)",
)
async def create_corrective_action(
    project_id: UUID,
    payload: CorrectiveActionCreate,
    user: CurrentUserDep,
    service: CorrectiveActionServiceDep,
) -> CorrectiveActionRead:
    """422 — не ровно один якорь, якорь не найден/чужой проект, узел не
    корневая причина, пустая формулировка."""
    try:
        action = await service.create(
            project_id,
            payload.formulation,
            root_cause_node_id=payload.root_cause_node_id,
            release_stage_id=payload.release_stage_id,
            created_by=user.id,
        )
    except CorrectiveActionInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return CorrectiveActionRead.model_validate(action, from_attributes=True)


@router.post(
    "/corrective-actions/{action_id}/approve",
    response_model=CorrectiveActionRead,
    summary="Утвердить действие: черновик Goal или Task + связь",
)
async def approve_corrective_action(
    action_id: UUID,
    payload: CorrectiveActionApprove,
    service: CorrectiveActionServiceDep,
) -> CorrectiveActionRead:
    """422 — повторный approve или недопустимый переход;
    404 — действия нет (или оно в чужом проекте)."""
    try:
        action = await service.approve(action_id, payload.target)
    except CorrectiveActionNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CorrectiveAction {action_id} not found",
        ) from err
    except CorrectiveActionInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return CorrectiveActionRead.model_validate(action, from_attributes=True)


@router.post(
    "/corrective-actions/{action_id}/reject",
    response_model=CorrectiveActionRead,
    summary="Отклонить корректирующее действие",
)
async def reject_corrective_action(
    action_id: UUID,
    service: CorrectiveActionServiceDep,
) -> CorrectiveActionRead:
    try:
        action = await service.reject(action_id)
    except CorrectiveActionNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CorrectiveAction {action_id} not found",
        ) from err
    except CorrectiveActionInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return CorrectiveActionRead.model_validate(action, from_attributes=True)


@router.post(
    "/corrective-actions/{action_id}/complete",
    response_model=CorrectiveActionRead,
    summary="Завершить корректирующее действие",
)
async def complete_corrective_action(
    action_id: UUID,
    service: CorrectiveActionServiceDep,
) -> CorrectiveActionRead:
    try:
        action = await service.complete(action_id)
    except CorrectiveActionNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"CorrectiveAction {action_id} not found",
        ) from err
    except CorrectiveActionInvariantError as err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err)
        ) from err
    return CorrectiveActionRead.model_validate(action, from_attributes=True)
