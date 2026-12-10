"""Модель Organization (таблица organizations)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class Organization(Base):
    """Организация (решение владельца D1: 1b — справочник без UI в этом пакете).

    Создаётся в миграции M2 (`b8c9d0e1f2a3`). Ссылки:
    - `users.organization_id` — сотрудник организации;
    - `projects.organization_id` — организация-заказчик работ по проекту.

    Обе ссылки `ON DELETE RESTRICT`: удаление организации с живыми пользователями
    или проектами запрещено, иначе они остались бы без области действия.
    """

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
