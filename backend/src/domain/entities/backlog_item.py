"""Доменная сущность BacklogItem (Элемент состава работ)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import BacklogItemState


@dataclass
class GranularityIssue:
    """Замечание валидатора гранулярности (DOMAIN.md §3.8).

    Args:
        field: Имя проверяемого поля.
        message: Текст замечания для человека.
        severity: `error` — создание блокируется; `warning` — не блокирует.
    """

    field: str
    message: str
    severity: str  # "error" | "warning"


@dataclass
class BacklogItem:
    """Элемент состава работ (шаг 5.1, пакет 7.1).

    След решения вниз: конкретная работа с оценкой в нормо-часах, разделом
    ПП № 87, приоритетом и порядком в составе. Связь с вводными — M:N
    (`backlog_item_premises`), «вводная → элемент».

    Args:
        project_id: UUID проекта (периметр).
        release_stage_id: UUID релиз-этапа (N:1).
        formulation: Формулировка элемента.
        estimate_norm_hours: Оценка в нормо-часах.
        priority: Приоритет 1–5.
        section_code: Раздел ПП № 87.

    Kwargs:
        order_index: Порядок в составе (по умолчанию 0).
        state: Состояние (по умолчанию DRAFT).
        source_decision_id: Решение-источник (nullable FK на decisions).
        premise_ids: UUID вводных-источников (M:N).
        granularity_warnings: Предупреждения валидатора гранулярности.
            Транзиентное поле домена — **в БД не сохраняется**, заполняется
            BacklogItemService при создании элемента.
        smart_warnings: SMART-предупреждения постановки (нет измеримого
            результата в формулировке и т.п.; шаг 1.3 плана методик,
            решение владельца Д4 — только предупреждения, создание не
            блокируют). Транзиентное поле — **в БД не сохраняется**.
        id: UUID элемента.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    # Обязательные (без default)
    project_id: UUID
    release_stage_id: UUID
    formulation: str
    estimate_norm_hours: Decimal
    priority: int
    section_code: str

    # Опциональные (с default)
    order_index: int = 0
    state: BacklogItemState = BacklogItemState.DRAFT
    source_decision_id: UUID | None = None
    premise_ids: list[UUID] = field(default_factory=list)
    granularity_warnings: list[GranularityIssue] = field(default_factory=list)
    smart_warnings: list[GranularityIssue] = field(default_factory=list)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
