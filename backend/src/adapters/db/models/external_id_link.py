"""Модель ExternalIdLink (таблица external_id_links, шаг 5.1).

Реестр соответствия внутренних объектов и идентификаторов обмена СОД.
`object_id` — внутренний UUID без FK (полиморфизм), целостность — сервисом.
Внутренние UUID не сериализуются как идентификаторы обмена (§4 плана).
"""

import uuid

from sqlalchemy import Boolean, Enum, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
)


class ExternalIdLinkModel(Base, TimestampMixin):
    """Связь внутреннего объекта с идентификатором СОД."""

    __tablename__ = "external_id_links"
    __table_args__ = (
        Index(
            "uq_external_id_links_active",
            "source",
            "external_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index(
            "uq_external_id_links_idempotency",
            "source",
            "idempotency_key",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index("idx_external_id_links_object", "object_type", "object_id"),
        Index("idx_external_id_links_external", "external_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    object_type: Mapped[ExternalIdObjectType] = mapped_column(
        Enum(
            ExternalIdObjectType,
            name="external_id_object_type",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    object_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    source: Mapped[ExternalIdSource] = mapped_column(
        Enum(
            ExternalIdSource,
            name="external_id_source",
            create_type=False,
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_version: Mapped[str] = mapped_column(String(50), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
