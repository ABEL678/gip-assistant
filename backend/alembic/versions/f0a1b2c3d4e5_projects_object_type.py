"""projects.object_type — тип объекта в зеркале проекта (шаг Г4)

Контракт спайна ред. 2.1 (`SPINE_CONTRACT_REV2.md`, §3.5, Г4): пресет разделов
в СОД адресуется **парой** «стадия + тип объекта» (`PRESETS[(stage,
object_type)]`, 8 комбинаций, §3.3), а в ГИП-Ассистенте у проекта была только
стадия — `section_presets.py:121-122` прямо фиксировал «у `projects` есть
`stage`, но нет `object_type`». Без типа объекта ГИП не может ни скопировать
правильный пресет из К0-b, ни объяснить различие наборов.

Значение приходит из СОД вместе с составом разделов (К0-a, поле `object_type` в
конверте снимка §3.1) и хранится здесь как зеркало; собственная правда ГИП по
нему не ведётся (П1).

Колонка **nullable**: на момент наката ни одного успешного pull К0-a не было,
поэтому `NULL` = «СОД тип ещё не сообщал». NOT NULL сделал бы все 25 живых
проектов неполными без источника значения.

Тип — PostgreSQL enum `object_type` (`create_type=False` в модели, чтобы
Alembic не создавал его дважды), значения строго по §3.1 контракта:
`residential` / `public` / `industrial` / `linear`.

Revision ID: f0a1b2c3d4e5
Revises: e1f2a3b4c5d6
Create Date: 2026-12-12
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f0a1b2c3d4e5"
down_revision: str | None = "e1f2a3b4c5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Значения типа объекта — дословно §3.1 контракта ред. 2.1.
_OBJECT_TYPES = ("residential", "public", "industrial", "linear")


def upgrade() -> None:
    op.execute(
        "CREATE TYPE object_type AS ENUM ("
        + ", ".join(f"'{value}'" for value in _OBJECT_TYPES)
        + ")"
    )
    op.add_column(
        "projects",
        sa.Column(
            "object_type",
            postgresql.ENUM(name="object_type", create_type=False),
            nullable=True,
        ),
    )
    logger.info("projects.object_type: добавлена nullable-колонка (enum)")


def downgrade() -> None:
    op.drop_column("projects", "object_type")
    op.execute("DROP TYPE object_type")
    logger.info("projects.object_type: колонка и тип удалены")
