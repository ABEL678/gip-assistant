"""Модель Project (таблица projects)."""

import uuid

from sqlalchemy import Enum, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    ObjectType,
    ObjectTypeSource,
    StageType,
)


class Project(Base, TimestampMixin):
    """Проект (см. ТЗ 3.0, раздел 4.3)."""

    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_owner_user_id", "owner_user_id"),
        Index("ix_projects_organization_id", "organization_id"),
        # Код проекта — **адрес** спайновских pull-маршрутов
        # (`/api/spine/projects/{project_code}/…`) и ключ, по которому
        # разрешается периметр доступа (аудит 15.12.2026, MAJOR-4). Без
        # уникальности `get_by_code` возвращал произвольную строку из
        # нескольких, то есть адрес переставал называть один периметр.
        UniqueConstraint("code", name="uq_projects_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    # nullable=True: нераспознанное значение сводится к NULL (M-3, шаг 0
    # миграции 848492512dbf); запись без стадии закрыта на входе DTO.
    stage: Mapped[StageType | None] = mapped_column(
        Enum(
            StageType,
            name="stage_type",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
        default=StageType.PD,
    )
    client: Mapped[str | None] = mapped_column(String(300), nullable=True)
    contract_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # Организация-заказчик работ по проекту (пакет R1.2, решение D1).
    # G-B07: участвует в проверках прав — организация проекта обязана быть
    # задана и совпадать с организацией пользователя/сервисного субъекта;
    # NULL — fail-closed (доступ только у ADMIN, см. project_access).
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # G-B01: NULL — «уровень не задан» (fail-closed), значения перечня
    # green/yellow/red — явная классификация. Прежний green по умолчанию
    # убран: он был fail-open.
    data_security_level: Mapped[DataSecurityLevel | None] = mapped_column(
        Enum(
            DataSecurityLevel,
            name="data_security_level",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
        default=None,
    )
    # Тип объекта — зеркало значения СОД (К0-a, ред. 2.1 §3.1/§3.3, шаг Г4).
    # NULL — СОД тип ещё не сообщал: до первого успешного pull К0-a пресет
    # по паре «стадия + тип объекта» выбрать нельзя (§3.5).
    object_type: Mapped[ObjectType | None] = mapped_column(
        Enum(
            ObjectType,
            name="object_type",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
    # Кем задано значение `object_type` (К0-a, ред. 2.5 §3.1, шаг Г5):
    # `sod` — человеком в СОД (норма), `gip` — разовым заданием ГИП (§3.7).
    # NULL — признак ещё не приходил (снимков с полем не было). Колонка только
    # описывает происхождение значения и не даёт ГИП права менять тип повторно;
    # ручная правка в СОД снимает признак на следующем pull (§3.4).
    object_type_source: Mapped[ObjectTypeSource | None] = mapped_column(
        Enum(
            ObjectTypeSource,
            name="object_type_source",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
