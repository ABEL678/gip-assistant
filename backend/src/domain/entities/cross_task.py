"""Доменная сущность CrossTask (ячейка матрицы смежников)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import CrossTaskStatus


@dataclass
class CrossTask:
    """Задание смежнику — ячейка матрицы.

    `status=None` — статус строки не распознан (терпимое чтение M-3), код — в
    `status_raw`; члена «на доработке» в `CrossTaskStatus` нет и не будет
    (B-1).
    """

    project_id: UUID
    from_section_code: str
    to_section_code: str
    status: CrossTaskStatus | None = CrossTaskStatus.NOT_STARTED
    #: Фактический код нераспознанного статуса (`None` у здоровой строки).
    status_raw: str | None = None
    description: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
