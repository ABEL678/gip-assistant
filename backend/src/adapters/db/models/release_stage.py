"""Модель ReleaseStage (таблица release_stages, шаг 5.1)."""

import uuid
from datetime import date

from sqlalchemy import Date, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import ReleaseStageStatus


class ReleaseStageModel(Base, TimestampMixin):
    """Релиз-этап договора (владелец календаря, К2)."""

    __tablename__ = "release_stages"
    __table_args__ = (
        Index("idx_release_stages_project", "project_id"),
        Index("idx_release_stages_status", "status"),
        Index("idx_release_stages_stage", "stage"),
        Index(
            "idx_release_stages_sections",
            "section_codes",
            postgresql_using="gin",
        ),
        Index(
            "uq_release_stages_spine_external_id",
            "spine_external_id",
            unique=True,
            postgresql_where=text("spine_external_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    # StageType в БД — строка с именем члена (PP/PD/RD), как tasks.status:
    # отдельный PG-тип для стадии не вводим (план 5.1 §2). Стадии `EP` нет
    # (контракт спайна ред. 2.3, §1.3); неизвестная строка читается отказом
    # домена (409), а не 500 — см. `stage_from_db`.
    stage: Mapped[str] = mapped_column(String(10), nullable=False, default="PD")
    status: Mapped[ReleaseStageStatus] = mapped_column(
        Enum(
            ReleaseStageStatus,
            name="release_stage_status",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=ReleaseStageStatus.PLAN,
        server_default=text("'plan'"),
    )
    planned_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    planned_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    section_codes: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    # Стабильный идентификатор обмена с СОД (К2): генерируется при первом push,
    # не производный от внутреннего UUID; имя/даты в него не входят.
    spine_external_id: Mapped[str | None] = mapped_column(
        String(200), nullable=True
    )
