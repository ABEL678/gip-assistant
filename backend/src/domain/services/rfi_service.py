"""RfiService — бизнес-логика RFI (Task с is_rfi=true).

RFI — особая разновидность Task (DOMAIN.md §4.6).
CRUD через TaskRepository (save для создания/обновления).
"""

import logging
from datetime import datetime
from uuid import UUID

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.decision_journal import (
    ACTION_MANUAL_ESCALATION,
    ENTITY_RFI,
    DecisionJournalEntry,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.ports.decision_journal import DecisionJournalRepository
from backend.src.domain.ports.repositories import (
    AgentLogRepository,
    DecisionRepository,
    GoalRepository,
    ProjectRepository,
    RfiRepository,
    TaskRepository,
)
from backend.src.domain.services.proposal_review import normalize_reason
from backend.src.domain.value_objects.enums import RfiState, TaskStatus, UserRole

logger = logging.getLogger(__name__)


class RfiService:
    """Сервис работы с RFI."""

    #: Значение agent_name в AgentLog для ручной (человеческой) эскалации.
    MANUAL_ACTOR_AGENT_NAME = "manual"

    def __init__(
        self,
        task_repo: TaskRepository,
        project_repo: ProjectRepository,
        decision_repo: DecisionRepository,
        goal_repo: GoalRepository,
        rfi_repo: RfiRepository,
        journal_repo: DecisionJournalRepository | None = None,
        log_repo: AgentLogRepository | None = None,
    ) -> None:
        self._task_repo = task_repo
        self._project_repo = project_repo
        self._decision_repo = decision_repo
        self._goal_repo = goal_repo
        self._rfi_repo = rfi_repo
        self._journal_repo = journal_repo
        self._log_repo = log_repo

    async def create(
        self,
        project_id: UUID,
        title: str,
        rfi_cause_decision_id: UUID | None = None,
        rfi_cause_goal_id: UUID | None = None,
        rfi_due_date=None,
        rfi_state: RfiState = RfiState.OPEN,
        deadline=None,
        assignee_id: UUID | None = None,
        is_complex: bool = False,
        description: str | None = None,
        source_proposal_id: UUID | None = None,
        proposal_approved_by: UUID | None = None,
        proposal_approved_at: datetime | None = None,
    ) -> Task:
        """Создать RFI (Task с is_rfi=true).

        Args:
            project_id: UUID проекта.
            title: Название RFI.
            rfi_cause_decision_id: Причина — решение.
            rfi_cause_goal_id: Причина — цель.
            rfi_due_date: Срок ожидания ответа.
            rfi_state: Состояние RFI (по умолчанию OPEN).
            deadline: Срок выполнения.
            assignee_id: Ответственный.
            is_complex: Комплексная задача.
            description: Описание.

        Raises:
            ValueError: если валидация не пройдена.
        """
        # 1. project_id существует
        project = await self._project_repo.get_by_id(project_id)
        if project is None:
            raise ValueError(f"Проект {project_id} не найден")

        # 2. Ровно одна причина (XOR)
        has_decision = rfi_cause_decision_id is not None
        has_goal = rfi_cause_goal_id is not None
        if not (has_decision ^ has_goal):
            raise ValueError(
                "Ровно одна причина обязательна: rfi_cause_decision_id XOR rfi_cause_goal_id"
            )

        # 3. Причина из того же проекта
        if rfi_cause_decision_id is not None:
            decision = await self._decision_repo.get_by_id(rfi_cause_decision_id)
            if decision is None:
                raise ValueError(f"Решение {rfi_cause_decision_id} не найдено")
            if decision.project_id != project_id:
                raise ValueError(
                    f"Решение {rfi_cause_decision_id} принадлежит другому проекту"
                )

        if rfi_cause_goal_id is not None:
            goal = await self._goal_repo.get_by_id(rfi_cause_goal_id)
            if goal is None:
                raise ValueError(f"Цель {rfi_cause_goal_id} не найдена")
            if goal.project_id != project_id:
                raise ValueError(
                    f"Цель {rfi_cause_goal_id} принадлежит другому проекту"
                )

        # 4. is_rfi = True (выставляется сервисом)
        task = Task(
            project_id=project_id,
            title=title,
            description=description,
            status=TaskStatus.NOT_STARTED,
            assignee_id=assignee_id,
            deadline=deadline,
            is_complex=is_complex,
            is_rfi=True,
            rfi_cause_decision_id=rfi_cause_decision_id,
            rfi_cause_goal_id=rfi_cause_goal_id,
            rfi_due_date=rfi_due_date,
            rfi_state=rfi_state,
            source_proposal_id=source_proposal_id,
            proposal_approved_by=proposal_approved_by,
            proposal_approved_at=proposal_approved_at,
        )
        return await self._task_repo.save(task)

    async def list_by_project(self, project_id: UUID) -> list[Task]:
        """Список RFI проекта."""
        return await self._rfi_repo.list_rfis_by_project(project_id)

    async def get(self, task_id: UUID) -> Task | None:
        """Найти RFI по ID."""
        task = await self._task_repo.get_by_id(task_id)
        if task is None or not task.is_rfi:
            return None
        return task

    async def update(
        self,
        task_id: UUID,
        *,
        title: str | None = None,
        deadline=None,
        assignee_id: UUID | None = None,
        is_complex: bool | None = None,
        rfi_cause_decision_id: UUID | None = None,
        rfi_cause_goal_id: UUID | None = None,
        rfi_due_date=None,
        rfi_state: RfiState | None = None,
    ) -> Task | None:
        """Обновить RFI.

        Примечание: None-sentinel — None означает «не менять поле».
        Для очистки rfi_cause_* нужно удалить RFI и создать заново.
        """
        task = await self._task_repo.get_by_id(task_id)
        if task is None or not task.is_rfi:
            return None

        if title is not None:
            task.title = title
        if deadline is not None:
            task.deadline = deadline
        if assignee_id is not None:
            task.assignee_id = assignee_id
        if is_complex is not None:
            task.is_complex = is_complex
        if rfi_cause_decision_id is not None:
            task.rfi_cause_decision_id = rfi_cause_decision_id
        if rfi_cause_goal_id is not None:
            task.rfi_cause_goal_id = rfi_cause_goal_id
        if rfi_due_date is not None:
            task.rfi_due_date = rfi_due_date
        if rfi_state is not None:
            task.rfi_state = rfi_state

        # Ревалидация причин после применения
        has_decision = task.rfi_cause_decision_id is not None
        has_goal = task.rfi_cause_goal_id is not None
        if not (has_decision ^ has_goal):
            raise ValueError(
                "Ровно одна причина обязательна: "
                "rfi_cause_decision_id XOR rfi_cause_goal_id"
            )

        # Проверка existence + same project для новых причин
        if rfi_cause_decision_id is not None:
            decision = await self._decision_repo.get_by_id(
                rfi_cause_decision_id
            )
            if decision is None:
                raise ValueError(
                    f"Решение {rfi_cause_decision_id} не найдено"
                )
            if decision.project_id != task.project_id:
                raise ValueError(
                    f"Решение {rfi_cause_decision_id} принадлежит другому проекту"
                )

        if rfi_cause_goal_id is not None:
            goal = await self._goal_repo.get_by_id(rfi_cause_goal_id)
            if goal is None:
                raise ValueError(f"Цель {rfi_cause_goal_id} не найдена")
            if goal.project_id != task.project_id:
                raise ValueError(
                    f"Цель {rfi_cause_goal_id} принадлежит другому проекту"
                )

        return await self._task_repo.save(task)

    async def delete(self, task_id: UUID) -> None:
        """Удалить RFI."""
        task = await self._task_repo.get_by_id(task_id)
        if task is None or not task.is_rfi:
            raise ValueError(f"RFI {task_id} не найден")
        await self._task_repo.delete(task_id)

    async def escalate(self, task_id: UUID) -> Task:
        """Эскалировать RFI (rfi_state = ESCALATED)."""
        task = await self._task_repo.get_by_id(task_id)
        if task is None or not task.is_rfi:
            raise ValueError(f"RFI {task_id} не найден")
        task.rfi_state = RfiState.ESCALATED
        return await self._task_repo.save(task)

    @staticmethod
    def require_decider(actor: User) -> None:
        """Ручная эскалация — только ГИП или ADMIN (как решение по RFI)."""
        if not (actor.is_administrator() or actor.role == UserRole.GIP):
            raise PermissionError(
                "ручная эскалация RFI доступна только ГИПу или администратору"
            )

    async def escalate_manual(
        self,
        task_id: UUID,
        *,
        actor: User,
        reason: str | None = None,
    ) -> Task:
        """Ручная эскалация RFI человеком (MINOR-1): ГИП/ADMIN + журнал.

        В отличие от ``escalate`` (внутренняя мутация для подтверждённого
        предложения агента), ручное действие человека:
        - доступно только ГИП или ADMIN (`PermissionError` иначе);
        - пишется в единый журнал решений (`decision_journal`,
          action=`manual_escalation`) с актором, ролью, временем, причиной
          (пустая/отсутствующая → «manual») и результатом (previous_state →
          escalated);
        - дублируется в `AgentLog` (actor_user_id, evidence с основанием и
          результатом).
        """
        self.require_decider(actor)
        task = await self._task_repo.get_by_id(task_id)
        if task is None or not task.is_rfi:
            raise ValueError(f"RFI {task_id} не найден")
        previous_state = _state_value(task.rfi_state)
        task.rfi_state = RfiState.ESCALATED
        saved = await self._task_repo.save(task)
        new_state = _state_value(saved.rfi_state)
        journal_reason = normalize_reason(reason) or "manual"
        evidence = {
            "manual": True,
            "previous_state": previous_state,
            "new_state": new_state,
            "reason": journal_reason,
            "result": "success",
        }
        if self._journal_repo is not None:
            await self._journal_repo.save(
                DecisionJournalEntry(
                    project_id=saved.project_id,
                    action=ACTION_MANUAL_ESCALATION,
                    entity_type=ENTITY_RFI,
                    entity_id=saved.id,
                    actor_user_id=actor.id,
                    actor_role=actor.role.value,
                    reason=journal_reason,
                    from_status=previous_state,
                    to_status=new_state,
                    details={
                        "manual": True,
                        "result": "success",
                        "reason": journal_reason,
                    },
                )
            )
        if self._log_repo is not None:
            await self._log_repo.save(
                AgentLogEntry(
                    action=ACTION_MANUAL_ESCALATION,
                    agent_name=self.MANUAL_ACTOR_AGENT_NAME,
                    actor_user_id=actor.id,
                    project_id=saved.project_id,
                    entity_type="rfi",
                    entity_id=saved.id,
                    result="success",
                    evidence=evidence,
                )
            )
        return saved


def _state_value(state: RfiState | str | None) -> str | None:
    """Строковое значение состояния RFI (None остаётся None)."""
    if state is None:
        return None
    return state.value if isinstance(state, RfiState) else str(state)
