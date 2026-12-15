"""Модель RootCauseNode (таблица `root_cause_nodes`).

Пакет 2 плана `docs/tasks/management_methods_plan.md` (онтология DOMAIN §6.1):
узел дерева причин сбоя. «5 почему» и диаграмма Исикавы — две визуализации
одного дерева; узел привязан к факту полиморфной парой
`(source_type, source_id)` без FK (прецедент `external_id_links`).

Ограничения — второй рубеж после домена (`validate_parent_link`,
`validate_root_cause_promotion`):

* `ck_root_cause_nodes_depth_range` — глубина 0…8 (предел дерева);
* `ck_root_cause_nodes_text_not_empty` — текст причины непустой;
* `uq_root_cause_nodes_one_root` — частичный уникальный индекс: ровно одна
  корневая причина на дерево (`source_key` в индексе через `COALESCE`,
  иначе NULL-ключи не конфликтовали бы).
"""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy import (
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import CauseSourceType


class RootCauseNodeModel(Base, TimestampMixin):
    """Узел дерева причин."""

    __tablename__ = "root_cause_nodes"
    __table_args__ = (
        CheckConstraint(
            "depth >= 0 AND depth <= 8",
            name="ck_root_cause_nodes_depth_range",
        ),
        CheckConstraint(
            "length(btrim(text)) > 0",
            name="ck_root_cause_nodes_text_not_empty",
        ),
        Index(
            "uq_root_cause_nodes_one_root",
            "source_type",
            "source_id",
            sql_text("COALESCE(source_key, '')"),
            unique=True,
            postgresql_where=sql_text("is_root_cause"),
        ),
        Index("ix_root_cause_nodes_project", "project_id"),
        Index(
            "ix_root_cause_nodes_source",
            "source_type",
            "source_id",
            "source_key",
        ),
        Index("ix_root_cause_nodes_parent", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_type: Mapped[CauseSourceType] = mapped_column(
        Enum(
            CauseSourceType,
            name="cause_source_type",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    source_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("root_cause_nodes.id", ondelete="CASCADE"),
        nullable=True,
    )
    text: Mapped[str] = mapped_column(String(1000), nullable=False)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_root_cause: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=sql_text("false"),
    )
    depth: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=sql_text("0")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
