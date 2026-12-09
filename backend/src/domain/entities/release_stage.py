"""Доменная сущность ReleaseStage (Релиз-этап)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID, uuid4

from backend.src.domain.value_objects.enums import ReleaseStageStatus, StageType


@dataclass
class ReleaseStage:
    """Релиз-этап договора (шаг 5.1, пакет 7.1).

    Владелец календаря (К2): плановая и фактическая рамка, разделы ПП № 87,
    которые этап покрывает. Связь с Result — M:N (`release_stage_results`):
    этап может реализовывать несколько результатов, результат может
    покрываться несколькими этапами (стадии ПД/РД).

    Args:
        project_id: UUID проекта (периметр).
        name: Название этапа договора.
        stage: Стадия проекта (переиспользуется существующий StageType).

    Kwargs:
        status: Статус этапа (по умолчанию PLAN).
        planned_start_date: Плановая дата начала.
        planned_end_date: Плановая дата окончания.
        actual_start_date: Фактическая дата начала.
        actual_end_date: Фактическая дата окончания.
        section_codes: Разделы ПП № 87, покрываемые этапом.
        result_ids: UUID результатов, реализуемых этапом (M:N).
        spine_external_id: Стабильный идентификатор обмена с СОД (К2),
            генерируется один раз при первом push; не производный от UUID.
        id: UUID этапа.
        created_at: Дата создания.
        updated_at: Дата обновления.
    """

    # Обязательные (без default)
    project_id: UUID
    name: str
    stage: StageType
    status: ReleaseStageStatus = ReleaseStageStatus.PLAN
    planned_start_date: date | None = None
    planned_end_date: date | None = None
    actual_start_date: date | None = None
    actual_end_date: date | None = None
    section_codes: list[str] = field(default_factory=list)
    result_ids: list[UUID] = field(default_factory=list)
    spine_external_id: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime | None = None
    updated_at: datetime | None = None
