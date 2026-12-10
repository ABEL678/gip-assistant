"""Модель ProjectMember (таблица project_members)."""

import uuid

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin


class ProjectMember(Base, TimestampMixin):
    """Членство пользователя в проекте (решение владельца D2: 2c).

    Изоляция доступа пока остаётся на `projects.owner_user_id` (подзадача R3.1);
    таблица вводится параллельно и заполняется backfill'ом владельцев, чтобы
    следующий шаг было на что опереть.

    Ограничения:
    - `uq_project_members_project_user` — пользователь в проекте ровно один раз;
    - `uq_project_members_id_project` — технический ключ `(id, project_id)` для
      составных FK следующих шагов (раздел и участник — из одного проекта);
    - `uq_project_members_one_gip` — частичный UNIQUE: у проекта не более одного
      ГИПа;
    - `ck_project_members_role_valid` — роль только из трёх кодов членства.

    Обе ссылки `ON DELETE CASCADE`: удаление проекта или пользователя убирает
    членство (история проекта при этом не затрагивается).
    """

    __tablename__ = "project_members"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "user_id",
            name="uq_project_members_project_user",
        ),
        UniqueConstraint("id", "project_id", name="uq_project_members_id_project"),
        Index("ix_project_members_user_id", "user_id"),
        Index(
            "uq_project_members_one_gip",
            "project_id",
            unique=True,
            postgresql_where=text("role_in_project = 'gip'"),
        ),
        CheckConstraint(
            "role_in_project IN ('gip', 'group_lead', 'observer')",
            name="ck_project_members_role_valid",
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
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_in_project: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="observer",
    )
