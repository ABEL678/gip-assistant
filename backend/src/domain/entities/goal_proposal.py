"""Доменная сущность GoalProposal (предложение цели).

Эфемерная схема для предложений системы (не сохраняется в БД).
Используется GoalProposalService и API-слоем.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID


@dataclass
class GoalProposal:
    """Предложение цели от системы.

    Args:
        formulation: Формулировка цели.
        rule: Название правила, которое сработало.

    Kwargs:
        deadline: Срок (опционально).
        priority: Приоритет (опционально).
        premise_ids: Какие вводные стали источником.
        confidence: Уверенность правила (0.0–1.0).
    """

    formulation: str
    rule: str  # "договор_срок", "тз_требование", ...
    deadline: date | None = None
    priority: int | None = None
    premise_ids: list[UUID] = field(default_factory=list)
    confidence: float = 1.0
    id: UUID | None = None  # генерируется в сервисе для UI key
    #: Статус ревью (G-B06): "active" | "rejected" — отклонённое не выдаётся
    #: как активное; след кто/когда/причина заполняется из журнала решений.
    status: str = "active"
    rejected_by: UUID | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
