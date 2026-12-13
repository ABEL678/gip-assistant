"""Модель SectionExecutorPlan (таблица `section_executor_plans`).

Решение руководителя раздела по объёму работ этапа (решение владельца:
«вычисляется количество исполнителей, оно спускается Руководителям разделов и
они определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд»).

Почему отдельная таблица, а не поле раздела: решение привязано к **паре**
«этап договора + раздел» (один раздел живёт в нескольких этапах, и на каждом у
него свой срок и свой объём), а сам объём — факт СОД (К4), который меняется от
снимка к снимку. Поэтому:

* `norm_hours_volume` — **снимок объёма на момент решения** (по нему проверялась
  сумма сил и субподряда; история обязана хранить, по чему проверяли, даже если
  К4 позже сообщит другой объём);
* `required_executors` — снимок расчёта ГИПа на момент решения (аудит «почему
  руководителю спустили именно столько людей»);
* `section_code` — копия кода раздела: код — ключ стыковки со СНО и СОД
  (правило П-4), он переживает переименование строки `project_sections`.

Ограничения:

* `uq_section_executor_plans_stage_section` — одно решение на пару
  «этап + раздел» (повторная запись — обновление, а не вторая строка);
* `ck_section_executor_plans_within_volume` — сумма своих сил и субподряда не
  больше объёма: домен проверяет то же самое до записи (409), но БД — последний
  рубеж, как у остальных инвариантов проекта;
* `ck_section_executor_plans_hours_not_negative` — отрицательных часов не бывает;
* `ix_section_executor_plans_project_stage` — выборка решений проекта по этапу.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin


class SectionExecutorPlanModel(Base, TimestampMixin):
    """Распределение объёма работ раздела: свои силы и субподряд."""

    __tablename__ = "section_executor_plans"
    __table_args__ = (
        UniqueConstraint(
            "release_stage_id",
            "project_section_id",
            name="uq_section_executor_plans_stage_section",
        ),
        CheckConstraint(
            "own_hours >= 0 AND subcontract_hours >= 0",
            name="ck_section_executor_plans_hours_not_negative",
        ),
        CheckConstraint(
            "own_hours + subcontract_hours <= norm_hours_volume",
            name="ck_section_executor_plans_within_volume",
        ),
        Index(
            "ix_section_executor_plans_project_stage",
            "project_id",
            "release_stage_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    release_stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("release_stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project_sections.id", ondelete="CASCADE"),
        nullable=False,
    )
    section_code: Mapped[str] = mapped_column(String(50), nullable=False)
    #: Снимок полного объёма работ раздела (К4 `burnup[].total_norm_hours`).
    norm_hours_volume: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    #: Снимок требования ГИПа (расчёт на момент решения); NULL — расчёт был
    #: недоступен (нет данных), но объём известен.
    required_executors: Mapped[int | None] = mapped_column(
        SmallInteger, nullable=True
    )
    own_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0")
    )
    subcontract_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0")
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
