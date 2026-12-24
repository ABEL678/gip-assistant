"""Модель User (таблица users)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class User(Base):
    """Пользователь (см. ТЗ 3.0, раздел 4.3)."""

    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_email",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
        # Допустимые роли (package R1.1): проверка на уровне БД, не только в домене.
        CheckConstraint(
            "role IN ('GIP', 'ORG_HEAD', 'GROUP_LEAD', 'ADMIN', 'OBSERVER')",
            name="ck_users_role_valid",
        ),
        Index("ix_users_organization_id", "organization_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="OBSERVER")
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # Организация сотрудника (пакет R1.2, решение D1). RESTRICT: организацию с
    # живыми пользователями удалить нельзя — они остались бы без области прав.
    # G-B07: область действия прав — NULL означает отказ не-администратору
    # (fail-closed), а не «все компании» (см. domain/services/project_access).
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Подтверждение email (задача 6.1a). NULL — адрес не подтверждён; момент
    # подтверждения фиксируется, чтобы факт нельзя было «потерять» повторной
    # записью пользователя. Сами токены — в email_verification_tokens.
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Deprecated (пакет R1.1): источник истины привилегий — роль ADMIN.
    # Колонка сохраняется в схеме до отдельной миграции удаления.
    is_admin: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
