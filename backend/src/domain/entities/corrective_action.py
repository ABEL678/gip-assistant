"""Доменная сущность CorrectiveAction (корректирующее действие, PDCA «Act»).

Пакет 2 плана `docs/tasks/management_methods_plan.md`, онтология DOMAIN §6.2.
Действие привязано **либо** к корневой причине дерева (`root_cause_node_id`),
**либо** к релиз-этапу (`release_stage_id`, разбор цикла) — ровно к одному из
двух (CHECK в БД и проверка домена).

Жизненный цикл: `proposed → approved | rejected`, `approved → done`.
Утверждение (`approve`) создаёт черновик `Goal` (состояние `PLAN`) или `Task`
(статус `NOT_STARTED`) в том же проекте и связывает его; повторный `approve`
запрещён — черновик создаётся ровно один раз.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import CorrectiveActionState

#: Максимальная длина формулировки действия (`corrective_actions.formulation`).
CORRECTIVE_ACTION_FORMULATION_MAX_LENGTH: int = 1000

#: Разрешённые переходы состояний (источник → допустимые целевые).
ALLOWED_TRANSITIONS: dict[CorrectiveActionState, frozenset[CorrectiveActionState]] = {
    CorrectiveActionState.PROPOSED: frozenset(
        {CorrectiveActionState.APPROVED, CorrectiveActionState.REJECTED}
    ),
    CorrectiveActionState.APPROVED: frozenset({CorrectiveActionState.DONE}),
    CorrectiveActionState.REJECTED: frozenset(),
    CorrectiveActionState.DONE: frozenset(),
}


class CorrectiveActionInvariantError(ValueError):
    """Нарушен инвариант корректирующего действия (ответ API — 422)."""


@dataclass
class CorrectiveAction:
    """Корректирующее действие.

    Args:
        project_id: UUID проекта (периметр; FK `projects` CASCADE).
        formulation: Формулировка действия (непустая, ≤ 1000 символов).

    Kwargs:
        root_cause_node_id: Корневая причина дерева (ровно один из двух якорей).
        release_stage_id: Релиз-этап разбора цикла (ровно один из двух якорей).
        state: Состояние (`proposed` по умолчанию).
        linked_goal_id: Созданный черновик `Goal` (заполняет `approve`).
        linked_task_id: Созданный черновик `Task` (заполняет `approve`).
        created_by: Автор действия (FK `users` SET NULL).
        id: UUID действия.
        created_at / updated_at: Метки времени строки.
    """

    project_id: UUID
    formulation: str
    root_cause_node_id: UUID | None = None
    release_stage_id: UUID | None = None
    state: CorrectiveActionState = CorrectiveActionState.PROPOSED
    linked_goal_id: UUID | None = None
    linked_task_id: UUID | None = None
    created_by: UUID | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None


def normalize_corrective_action_formulation(formulation: str) -> str:
    """Проверить формулировку действия (непустая, ≤ 1000 символов)."""
    value = (formulation or "").strip()
    if not value:
        raise CorrectiveActionInvariantError(
            "формулировка корректирующего действия не может быть пустой"
        )
    if len(value) > CORRECTIVE_ACTION_FORMULATION_MAX_LENGTH:
        raise CorrectiveActionInvariantError(
            "формулировка корректирующего действия длиннее "
            f"{CORRECTIVE_ACTION_FORMULATION_MAX_LENGTH} символов"
        )
    return value


def validate_action_anchor(
    root_cause_node_id: UUID | None,
    release_stage_id: UUID | None,
) -> None:
    """Проверить якорь действия: ровно один — причина или этап."""
    if (root_cause_node_id is None) == (release_stage_id is None):
        raise CorrectiveActionInvariantError(
            "нужен ровно один якорь: root_cause_node_id или release_stage_id"
        )


def ensure_transition(
    current: CorrectiveActionState,
    target: CorrectiveActionState,
) -> None:
    """Проверить допустимость перехода состояния действия.

    Raises:
        CorrectiveActionInvariantError: переход недопустим (в т.ч. повторный
            `approve`).
    """
    if target not in ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise CorrectiveActionInvariantError(
            f"недопустимый переход корректирующего действия: "
            f"{current.value} → {target.value}"
        )
