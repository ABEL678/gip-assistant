"""Модель ProjectSection (таблица project_sections)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base, TimestampMixin
from backend.src.domain.value_objects.enums import SectionMirrorState, SectionOrigin


class ProjectSection(Base, TimestampMixin):
    """Раздел проекта (подзадача R1.3, форма — по образцу `Section` СОД).

    Раздел принадлежит проекту и хранится данными, а не константой в коде:
    `project` FK (`ON DELETE CASCADE`), `code` уникален в проекте, `name`,
    `order`. Ограничения:

    - `uq_project_sections_project_code` — код раздела уникален в проекте;
    - `uq_project_sections_id_project` — технический ключ `(id, project_id)`
      для составных FK (`project_member_sections` в этом же шаге, составные FK
      фактов — ревизия M4);
    - `ck_project_sections_code_not_blank`, `ck_project_sections_name_not_blank`
      — пустая строка вместо кода/названия запрещена на уровне БД;
    - `ix_project_sections_project_order` — выборка разделов проекта по
      порядку.

    `code` — ключ стыковки со спайном и СОД, поэтому не переименовывается при
    наличии ссылок (правило П-4). Длина — `VARCHAR(50)`, как у строковых кодов
    факторов (`tasks.section_code`, `cross_tasks.*_section_code`,
    `documents.section_code`): сид копирует коды фактов в справочник, и при
    `VARCHAR(20)` живой код длиннее 20 символов ронял бы сид/CLI ошибкой
    `StringDataRightTruncation`, а после составных FK (R1.6) стал бы физически
    непредставим (аудит P-3, ревизия `e1f2a3b4c5d6`). СОД-совпадение длины
    здесь не аргумент: стыковка идёт по значению кода, а не по типу колонки.
    `full_code` в этом пакете не вводится (нет `projects.base_code`).
    """

    __tablename__ = "project_sections"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "code",
            name="uq_project_sections_project_code",
        ),
        UniqueConstraint("id", "project_id", name="uq_project_sections_id_project"),
        Index("ix_project_sections_project_order", "project_id", "order"),
        CheckConstraint(
            "btrim(code) <> ''",
            name="ck_project_sections_code_not_blank",
        ),
        CheckConstraint(
            "btrim(name) <> ''",
            name="ck_project_sections_name_not_blank",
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
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Состояние строки как зеркала состава СОД (ред. 2.1 §3.4, шаг Г5).
    # `archived` вместо удаления: строка переживает исчезновение кода из
    # снимка К0-a, чтобы история фактов не теряла раздел. `orphan_referenced` —
    # кода нет в СОД, но факты ГИП на него ссылаются (блокирующая диагностика).
    # Серверный default нужен сидам и ручному добавлению раздела в ГИП.
    mirror_state: Mapped[SectionMirrorState] = mapped_column(
        Enum(
            SectionMirrorState,
            name="section_mirror_state",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=False,
        default=SectionMirrorState.ACTIVE,
        server_default=text("'active'"),
    )
    # Происхождение раздела по данным СОД (К0-a, ред. 2.5 §3.2): `preset` /
    # `manual` / `assigned`. NULL — СОД происхождение ещё не сообщал (снимков с
    # полем не было): «не сообщили» не равно «происхождения нет», поэтому
    # отсутствие поля в снимке известное значение не стирает.
    origin: Mapped[SectionOrigin | None] = mapped_column(
        Enum(
            SectionOrigin,
            name="section_origin",
            create_type=False,
            values_callable=lambda e: [x.value for x in e],
        ),
        nullable=True,
    )
    # Спутники `origin="assigned"` (§3.2, §3.7): инициатор задания ГИП
    # (отображаемое имя, не UUID) и момент задания. У прочих `origin` — NULL.
    assigned_by_label: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
