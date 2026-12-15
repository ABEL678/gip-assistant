"""PriorityMatrixService — read-only проекция Эйзенхауэра (шаг 1.4 методик).

Матрица важности/срочности **вычисляется** из существующих данных, ручного
ввода квадранта нет (план §7, страховка «анкета вместо линзы»):

* важность — `task.priority <= 2` **или** связь с целью высокого приоритета
  (`Goal.priority <= 2`): напрямую (`rfi_cause_goal_id`) или через решение
  (`decision_id → Decision.goal_ids`);
* срочность — просрочка (`deadline < today` у незавершённой задачи), срок
  ≤ `PRIORITY_MATRIX_URGENT_WORKING_DAYS` рабочих дней, блокирующий RFI
  (открытый запрос информации: `rfi_state` в `BLOCKING_RFI_STATES`) или
  просроченный/наступивший срок RFI (`rfi_due_date`).

Порог рабочих дней — константа модуля (решение пакета 1: «срок ≤ N рабочих
дней»); значение возвращается в ответе, чтобы порог был виден человеку.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from uuid import UUID

from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import (
    DecisionRepository,
    GoalRepository,
    TaskRepository,
)
from backend.src.domain.value_objects.enums import (
    PriorityQuadrant,
    RfiState,
    TaskStatus,
)

#: «Срочно» — срок не дальше N рабочих дней (константа пакета 1).
PRIORITY_MATRIX_URGENT_WORKING_DAYS: int = 3

#: «Важно» — приоритет задачи/цели не хуже 2 по шкале 1–5.
PRIORITY_MATRIX_HIGH_PRIORITY: int = 2

#: Закрытые статусы задачи: срок закрытой задачи не делает её срочной.
_TERMINAL_TASK_STATUSES = frozenset({TaskStatus.DONE, TaskStatus.CANCELLED})

#: Блокирующий RFI — запрос без ответа (ответ получен → уже не блокирует).
BLOCKING_RFI_STATES = frozenset({RfiState.OPEN, RfiState.SENT, RfiState.ESCALATED})


@dataclass
class PriorityMatrixEntry:
    """Строка проекции: важность, срочность, квадрант и основания."""

    task_id: UUID
    title: str
    importance: bool
    urgency: bool
    quadrant: PriorityQuadrant
    priority: int | None = None
    deadline: date | None = None
    reasons: list[str] = field(default_factory=list)


def working_days_until(today: date, deadline: date) -> int:
    """Рабочих дней (пн–пт) от `today` до `deadline` включительно.

    `deadline <= today` → 0 (срок наступил или прошёл), отрицательных
    значений нет: просрочка выражается отдельным признаком.
    """
    if deadline <= today:
        return 0
    days = 0
    cursor = today
    while cursor < deadline:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            days += 1
    return days


def quadrant_for(importance: bool, urgency: bool) -> PriorityQuadrant:
    """Квадрант по двум признакам (таблица Эйзенхауэра)."""
    if importance and urgency:
        return PriorityQuadrant.DO_NOW
    if importance:
        return PriorityQuadrant.SCHEDULE
    if urgency:
        return PriorityQuadrant.DELEGATE
    return PriorityQuadrant.LATER


class PriorityMatrixService:
    """Проекция важности и срочности задач проекта (без записи)."""

    def __init__(
        self,
        task_repo: TaskRepository,
        decision_repo: DecisionRepository,
        goal_repo: GoalRepository,
    ) -> None:
        self._task_repo = task_repo
        self._decision_repo = decision_repo
        self._goal_repo = goal_repo

    async def build(
        self,
        project_id: UUID,
        *,
        today: date | None = None,
    ) -> list[PriorityMatrixEntry]:
        """Построить проекцию по задачам проекта.

        `today` — точка отсчёта срочности (по умолчанию — сегодня); параметр
        нужен для детерминированных тестов.

        Задачи без срока и без признаков важности попадают в квадрант
        «отложить»: проекция показывает состояние данных, а не выдумывает
        срочность (DOMAIN §4.4.1).

        Закрытые задачи (`DONE`/`CANCELLED`) в проекцию **не входят**: она
        показывает рабочую очередь, а не закрытый объём. Поэтому приоритет
        или RFI закрытой задачи не делают её важной/срочной — до `_importance`
        и `_urgency` такие задачи не доходят.
        """
        as_of = today or date.today()
        tasks = await self._task_repo.get_by_project(project_id)
        entries: list[PriorityMatrixEntry] = []
        for task in tasks:
            if task.status in _TERMINAL_TASK_STATUSES:
                continue
            reasons: list[str] = []
            importance = await self._importance(task, reasons)
            urgency = self._urgency(task, as_of, reasons)
            entries.append(
                PriorityMatrixEntry(
                    task_id=task.id,
                    title=task.title,
                    importance=importance,
                    urgency=urgency,
                    quadrant=quadrant_for(importance, urgency),
                    priority=task.priority,
                    deadline=task.deadline,
                    reasons=reasons,
                )
            )
        order = {
            PriorityQuadrant.DO_NOW: 0,
            PriorityQuadrant.SCHEDULE: 1,
            PriorityQuadrant.DELEGATE: 2,
            PriorityQuadrant.LATER: 3,
        }
        entries.sort(
            key=lambda e: (
                order[e.quadrant],
                e.deadline or date.max,
                e.title,
            )
        )
        return entries

    # ---------- Признаки ----------

    async def _importance(self, task: Task, reasons: list[str]) -> bool:
        """Важность: приоритет задачи ≤ 2 или связь с целью высокого приоритета."""
        important = False
        if task.priority is not None and task.priority <= PRIORITY_MATRIX_HIGH_PRIORITY:
            important = True
            reasons.append(f"приоритет задачи {task.priority} (1–2)")

        goal_ids: list[UUID] = []
        if task.rfi_cause_goal_id is not None:
            goal_ids.append(task.rfi_cause_goal_id)
        if task.decision_id is not None:
            decision = await self._decision_repo.get_by_id(task.decision_id)
            if decision is not None:
                goal_ids.extend(decision.goal_ids or [])

        for goal_id in dict.fromkeys(goal_ids):
            goal = await self._goal_repo.get_by_id(goal_id)
            if goal is None or goal.priority is None:
                continue
            if goal.priority <= PRIORITY_MATRIX_HIGH_PRIORITY:
                important = True
                reasons.append(
                    f"связь с целью {goal_id} приоритета {goal.priority}"
                )
        return important

    def _urgency(self, task: Task, today: date, reasons: list[str]) -> bool:
        """Срочность: просрочка, срок ≤ N рабочих дней, блокирующий RFI, срок RFI.

        Ветки срочности по сроку задачи и по сроку ответа на RFI закрытую
        задачу не срочат (`_TERMINAL_TASK_STATUSES`); сюда закрытые задачи
        вообще не доходят — `build()` их отбрасывает.
        """
        urgent = False
        terminal = task.status in _TERMINAL_TASK_STATUSES

        if task.deadline is not None and not terminal:
            if task.deadline < today:
                urgent = True
                reasons.append(f"просрочено с {task.deadline}")
            else:
                left = working_days_until(today, task.deadline)
                if left <= PRIORITY_MATRIX_URGENT_WORKING_DAYS:
                    urgent = True
                    reasons.append(
                        f"срок {task.deadline}: осталось {left} раб. дн. "
                        f"(порог {PRIORITY_MATRIX_URGENT_WORKING_DAYS})"
                    )

        if task.is_rfi and task.rfi_state in BLOCKING_RFI_STATES:
            urgent = True
            reasons.append(f"блокирующий RFI в состоянии {task.rfi_state.value}")

        if task.is_rfi and task.rfi_due_date is not None and not terminal:
            if task.rfi_due_date <= today or (
                working_days_until(today, task.rfi_due_date)
                <= PRIORITY_MATRIX_URGENT_WORKING_DAYS
            ):
                urgent = True
                reasons.append(f"срок ответа на RFI {task.rfi_due_date}")

        return urgent
