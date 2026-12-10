"""Модель ProjectMemberSection (таблица project_member_sections).

Связь участника проекта с разделами — **join-таблица**, а не массив кодов
(решение PM §2.2 плана `_analysis/plan_roles_v3.md`): только FK может
гарантировать, что код существует и что раздел и участник — из одного
проекта.

Модель введена в ревизии M3 подзадачи R1.3 (DDL обеих таблиц в одной
ревизии — §4.1 плана); репозиторий и сервис выдачи дисциплин — подзадача
R1.4.

Ограничения:

- `uq_project_member_sections_member_section` — повторная выдача дисциплины
  идемпотентна на уровне БД;
- `ix_project_member_sections_section` — запрос «кто отвечает за раздел X»;
- составной FK `(project_member_id, project_id)` → `project_members(id,
  project_id)` и `(project_section_id, project_id)` → `project_sections(id,
  project_id)`, оба `ON DELETE CASCADE`: участник и раздел обязаны быть из
  одного проекта, а удаление любого из них чистит связь автоматически.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base


class ProjectMemberSection(Base):
    """Дисциплина участника проекта (строка `project_member_sections`)."""

    __tablename__ = "project_member_sections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_member_id", "project_id"],
            ["project_members.id", "project_members.project_id"],
            name="fk_project_member_sections_member_id_project",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["project_section_id", "project_id"],
            ["project_sections.id", "project_sections.project_id"],
            name="fk_project_member_sections_section_id_project",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "project_member_id",
            "project_section_id",
            name="uq_project_member_sections_member_section",
        ),
        Index("ix_project_member_sections_section", "project_section_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    project_member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    project_section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
