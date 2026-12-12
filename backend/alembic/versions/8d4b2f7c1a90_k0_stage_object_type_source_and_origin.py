"""признаки задания: projects.object_type_source и project_sections.origin/assigned_*

Пакет закрытия двух дефектов зеркала К0 (контракт спайна ред. 2.5, §3.1, §3.2,
§3.4, §8 Г4/Г5). Ручная миграция (не autogenerate): только additive-объекты,
ни одна существующая колонка и ни одно значение enum не меняются.

**Что добавляется и зачем.**

1. `projects.object_type_source` — кем задано значение типа объекта:
   `sod` (человек в СОД, норма) или `gip` (разовое задание ГИП, §3.7).
   Признак нужен человеку в СОД, чтобы он видел происхождение значения и не
   «исправлял» его как ошибку; права менять тип повторно он не даёт.
2. `project_sections.origin` — происхождение раздела по данным СОД:
   `preset` / `manual` / `assigned`. До ревизии `origin` **разбирался**, но
   никуда не писался (зеркало его теряло), а значения `assigned` в перечне не
   было вовсе — снимок с разделом, заведённым заданием ГИП, отклонялся бы как
   «неизвестное значение».
3. `project_sections.assigned_by_label` / `assigned_at` — спутники
   `origin="assigned"` (§3.2, §3.7): инициатор задания (отображаемое имя, **не**
   UUID) и момент задания. У прочих `origin` — `NULL`.

Все три колонки **nullable**: на момент наката снимков с этими полями не было,
поэтому `NULL` = «СОД признак ещё не сообщал». NOT NULL потребовал бы выдумать
значение, которого СОД не присылал.

Типы — PostgreSQL enum `object_type_source` и `section_origin`
(`create_type=False` в моделях, чтобы Alembic не создавал их дважды).
`section_origin` создаётся сразу с тремя значениями §3.2 — включая `assigned`.

**Стадия проекта** (`projects.stage`) колонкой не меняется: стадия уже хранится
строкой `VARCHAR(10)`, задача — начать **применять** значение снимка К0-a.
Миграции данных не требуется: значения стадии `PP`/`PD`/`RD` из снимка
ложатся в существующую колонку, а `P` нормализуется на границе чтения.

Откат безопасен и обратим: колонки не источник истины, их потеря искажает
только диагностику происхождения (СОД пришлёт признаки повторно следующим
pull'ом). Существующие строки разделов после отката остаются как есть.

Revision ID: 8d4b2f7c1a90
Revises: 7c1d9e3a5b02
Create Date: 2026-12-15
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8d4b2f7c1a90"
down_revision: str | None = "7c1d9e3a5b02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Новые PG-типы и их значения — дословно §3.1/§3.2 контракта ред. 2.5.
NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("object_type_source", ("sod", "gip")),
    ("section_origin", ("preset", "manual", "assigned")),
)


def _enum(name: str) -> postgresql.ENUM:
    """Ссылка на созданный в этой же миграции тип (без второго CREATE TYPE)."""
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()

    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.add_column(
        "projects",
        sa.Column(
            "object_type_source",
            _enum("object_type_source"),
            nullable=True,
        ),
    )
    op.add_column(
        "project_sections",
        sa.Column("origin", _enum("section_origin"), nullable=True),
    )
    op.add_column(
        "project_sections",
        sa.Column("assigned_by_label", sa.String(255), nullable=True),
    )
    op.add_column(
        "project_sections",
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), nullable=True
        ),
    )
    logger.info(
        "признаки задания: projects.object_type_source и "
        "project_sections.origin/assigned_by_label/assigned_at добавлены "
        "(nullable, значения не заполняются — СОД пришлёт их pull'ом)"
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_column("project_sections", "assigned_at")
    op.drop_column("project_sections", "assigned_by_label")
    op.drop_column("project_sections", "origin")
    op.drop_column("projects", "object_type_source")

    for name, _values in NEW_ENUM_TYPES:
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
    logger.info(
        "признаки задания: колонки и оба типа удалены (диагностика "
        "происхождения потеряна, данные СОД не затронуты)"
    )
