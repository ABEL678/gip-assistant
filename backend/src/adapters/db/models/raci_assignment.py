"""Модель RaciAssignment (таблица `raci_assignments`).

Шаг 1.1 плана `docs/tasks/management_methods_plan.md`: RACI-роли A/C/I на
объектах проекта (Task, BacklogItem, Decision). **R** — существующий
ответственный (`tasks.assignee_id`, решение владельца Д1), в таблицу не
пишется.

Полиморфная ссылка `(object_type, object_id)` — без FK (прецедент
`external_id_links`): объект может быть строкой трёх разных таблиц, и
каскадное удаление объекта ролями не управляется (строки ролей удаляет
домен/сервис).

Ограничения (второй рубеж после домена, `validate_raci_invariants`):

* `uq_raci_assignments_object_role_user` — одна роль одному человеку на
  объекте (NULL-субъекты не конфликтуют: `NULLS DISTINCT` в PostgreSQL);
* `uq_raci_assignments_object_role_section` — одна роль одному разделу на
  объекте;
* `uq_raci_assignments_accountable` — частичный уникальный индекс: **ровно
  один** `accountable` на объект (второй INSERT отвергается БД);
* `ck_raci_assignments_one_subject` — ровно один субъект роли: `user_id`
  **или** `section_code`.
"""

import uuid

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import RaciObjectType, RaciRole


class RaciAssignmentModel(Base, TimestampMixin):
    """RACI-роль на объекте проекта."""

    __tablename__ = "raci_assignments"
    __table_args__ = (
        UniqueConstraint(
            "object_type",
            "object_id",
            "role",
            "user_id",
            name="uq_raci_assignments_object_role_user",
        ),
        UniqueConstraint(
            "object_type",
            "object_id",
            "role",
            "section_code",
            name="uq_raci_assignments_object_role_section",
        ),
        Index(
            "uq_raci_assignments_accountable",
            "object_type",
            "object_id",
            unique=True,
            postgresql_where=text("role = 'accountable'"),
        ),
        CheckConstraint(
            "(user_id IS NOT NULL) <> (section_code IS NOT NULL)",
            name="ck_raci_assignments_one_subject",
        ),
        Index("ix_raci_assignments_object", "object_type", "object_id"),
        Index("ix_raci_assignments_project", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    object_type: Mapped[RaciObjectType] = mapped_column(
        Enum(
            RaciObjectType,
            name="raci_object_type",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    object_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[RaciRole] = mapped_column(
        Enum(
            RaciRole,
            name="raci_role",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    section_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
