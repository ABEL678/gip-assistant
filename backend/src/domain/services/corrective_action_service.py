"""CorrectiveActionService — корректирующие действия PDCA «Act» (пакет 2).

Действие привязано к корневой причине дерева **или** к релиз-этапу разбора
цикла (ровно один якорь). Утверждение ГИПа (`approve`) создаёт **черновик**
`Goal` (состояние `PLAN`) или `Task` (статус `NOT_STARTED`) в том же проекте и
связывает его (`linked_goal_id` / `linked_task_id`); действие уходит в
`approved`. Переходы: `proposed → approved | rejected`, `approved → done`;
повторный `approve` запрещён — черновик создаётся ровно один раз.

Сервис не знает о HTTP: `CorrectiveActionNotFoundError` — 404,
`CorrectiveActionInvariantError` — 422.
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.corrective_action import (
    CorrectiveAction,
    CorrectiveActionInvariantError,
    ensure_transition,
    normalize_corrective_action_formulation,
    validate_action_anchor,
)
from backend.src.domain.entities.goal import Goal
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import (
    CorrectiveActionRepository,
    GoalRepository,
    ReleaseStageRepository,
    RootCauseRepository,
    TaskRepository,
)
from backend.src.domain.value_objects.enums import (
    CorrectiveActionState,
    GoalState,
    TaskStatus,
)

#: Цели утверждения: черновик цели или черновик задачи.
APPROVE_TARGETS = frozenset({"goal", "task"})


class CorrectiveActionNotFoundError(LookupError):
    """Корректирующее действие не найдено (ответ API — 404)."""


class CorrectiveActionService:
    """Корректирующие действия: создание, утверждение, отклонение, завершение."""

    def __init__(
        self,
        action_repo: CorrectiveActionRepository,
        root_cause_repo: RootCauseRepository,
        release_stage_repo: ReleaseStageRepository,
        goal_repo: GoalRepository,
        task_repo: TaskRepository,
    ) -> None:
        self._action_repo = action_repo
        self._root_cause_repo = root_cause_repo
        self._stage_repo = release_stage_repo
        self._goal_repo = goal_repo
        self._task_repo = task_repo

    # ---------- Чтение ----------

    async def list_actions(self, project_id: UUID) -> list[CorrectiveAction]:
        """Все корректирующие действия проекта."""
        return await self._action_repo.list_by_project(project_id)

    # ---------- Запись ----------

    async def create(
        self,
        project_id: UUID,
        formulation: str,
        *,
        root_cause_node_id: UUID | None = None,
        release_stage_id: UUID | None = None,
        created_by: UUID | None = None,
    ) -> CorrectiveAction:
        """Создать действие (черновик ГИПа, состояние `proposed`).

        Raises:
            CorrectiveActionInvariantError: пустая/длинная формулировка, не
                ровно один якорь, якорь не найден или из другого проекта,
                узел не помечен корневой причиной.
        """
        value = normalize_corrective_action_formulation(formulation)
        validate_action_anchor(root_cause_node_id, release_stage_id)
        if root_cause_node_id is not None:
            node = await self._root_cause_repo.get_by_id(root_cause_node_id)
            if node is None:
                raise CorrectiveActionInvariantError(
                    f"узел дерева причин не найден: {root_cause_node_id}"
                )
            if node.project_id != project_id:
                raise CorrectiveActionInvariantError(
                    "корневая причина относится к другому проекту"
                )
            if not node.is_root_cause:
                raise CorrectiveActionInvariantError(
                    "действие привязывается к корневой причине: узел не "
                    "помечен корневым"
                )
        else:
            stage = await self._stage_repo.get(release_stage_id)
            if stage is None:
                raise CorrectiveActionInvariantError(
                    f"релиз-этап не найден: {release_stage_id}"
                )
            if stage.project_id != project_id:
                raise CorrectiveActionInvariantError(
                    "релиз-этап относится к другому проекту"
                )
        action = CorrectiveAction(
            project_id=project_id,
            formulation=value,
            root_cause_node_id=root_cause_node_id,
            release_stage_id=release_stage_id,
            created_by=created_by,
        )
        return await self._action_repo.save(action)

    async def approve(
        self,
        action_id: UUID,
        target: str,
    ) -> CorrectiveAction:
        """Утвердить действие и создать черновик `Goal` или `Task`.

        Raises:
            CorrectiveActionNotFoundError: действия нет.
            CorrectiveActionInvariantError: переход недопустим (в т.ч.
                повторный `approve`), цель не `goal`/`task`.
        """
        action = await self._get(action_id)
        target_value = (target or "").strip().lower()
        if target_value not in APPROVE_TARGETS:
            raise CorrectiveActionInvariantError(
                "цель утверждения — 'goal' или 'task'"
            )
        ensure_transition(action.state, CorrectiveActionState.APPROVED)
        if action.linked_goal_id is not None or action.linked_task_id is not None:
            raise CorrectiveActionInvariantError(
                "действие уже связано с черновиком: повторное утверждение "
                "запрещено"
            )
        if target_value == "goal":
            goal = await self._goal_repo.save(
                Goal(
                    project_id=action.project_id,
                    formulation=action.formulation,
                    state=GoalState.PLAN,
                    created_by=action.created_by,
                )
            )
            action.linked_goal_id = goal.id
        else:
            task = await self._task_repo.save(
                Task(
                    project_id=action.project_id,
                    title=action.formulation,
                    description=None,
                    status=TaskStatus.NOT_STARTED,
                    source="corrective_action",
                )
            )
            action.linked_task_id = task.id
        action.state = CorrectiveActionState.APPROVED
        return await self._action_repo.save(action)

    async def reject(self, action_id: UUID) -> CorrectiveAction:
        """Отклонить действие (`proposed → rejected`)."""
        action = await self._get(action_id)
        ensure_transition(action.state, CorrectiveActionState.REJECTED)
        action.state = CorrectiveActionState.REJECTED
        return await self._action_repo.save(action)

    async def complete(self, action_id: UUID) -> CorrectiveAction:
        """Завершить действие (`approved → done`)."""
        action = await self._get(action_id)
        ensure_transition(action.state, CorrectiveActionState.DONE)
        action.state = CorrectiveActionState.DONE
        return await self._action_repo.save(action)

    # ---------- Внутренние ----------

    async def _get(self, action_id: UUID) -> CorrectiveAction:
        action = await self._action_repo.get_by_id(action_id)
        if action is None:
            raise CorrectiveActionNotFoundError(
                f"корректирующее действие не найдено: {action_id}"
            )
        return action
