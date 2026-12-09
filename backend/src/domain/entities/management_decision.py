"""Доменная сущность ManagementDecision (решение со следом)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import (
    ManagementDecisionBasis,
    ManagementDecisionStatus,
)


@dataclass
class ManagementDecision:
    """Управленческое решение со следом (шаг 5.2, пакет 7.2).

    Статусы: предложено → утверждено → передано → реализовано → проверено.
    «Решение без следа вниз не передаётся»: передача возможна только при
    наличии ImplementationPlan с элементами, план-периодами, человеко-часами
    и DoD-критериями.

    Args:
        project_id: UUID проекта (периметр).
        release_stage_id: UUID релиз-этапа.
        formulation: Формулировка решения.
        basis: Основание (BI-срез / правило / LLM-предложение).

    Kwargs:
        rationale: Обоснование.
        basis_ref: Ссылка на источник основания (BI-срез/правило/LLM-вызов).
        status: Статус (по умолчанию PROPOSED).
        created_by: Кто создал.
        approved_by: Кто утвердил (ГИП).
        approved_at: Когда утверждено.
        sent_at: Когда передано в СОД.
        implemented_at: Когда подтверждено реализованным (вручную, 5.2).
        verified_at: Когда проверено (вручную, 5.2).
        id: UUID решения.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    project_id: UUID
    release_stage_id: UUID
    formulation: str
    basis: ManagementDecisionBasis

    rationale: str | None = None
    basis_ref: str | None = None
    status: ManagementDecisionStatus = ManagementDecisionStatus.PROPOSED
    created_by: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    sent_at: datetime | None = None
    implemented_at: datetime | None = None
    verified_at: datetime | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
