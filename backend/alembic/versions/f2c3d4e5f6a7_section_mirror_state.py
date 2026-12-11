"""project_sections.mirror_state — состояние зеркала разделов (шаг Г5)

Правка П1 (контракт ред. 2.1, §1.1): состав разделов — источник истины СОД,
ГИП — **зеркало**, собственной правды не ведёт. `project_sections` остаётся как
кэш/зеркало, и по §3.4 расхождение разрешается так:

| Сценарий в СОД | Что делает ГИП | Запись в зеркале |
|---|---|---|
| раздел есть в снимке К0-a | перезаписывает `name`/`order` | `active` |
| кода в снимке нет | строку **не удаляет** | `archived` |
| кода в снимке нет, но факты ГИП на него ссылаются | не удаляет и не архивирует молча — блокирующая диагностика | `orphan_referenced` |

До этой ревизии колонки не было вовсе: `project_sections` знал только
«раздел существует», а различие «архивирован в СОД» / «локальная сирота»
фиксировать было негде — именно на этом различии §3.4 и держится.

Серверный default `'active'`: все 476 живых строк на момент наката — строки
действующих разделов, никакой миграции данных не нужно (колонка NOT NULL с
default заполняет их в том же `ALTER TABLE`).

Тип — PostgreSQL enum `section_mirror_state` (`create_type=False` в модели).

Откат безопасен: колонка не источник истины, её потеря не искажает данные
разделов — только теряет состояние зеркала.

Revision ID: f2c3d4e5f6a7
Revises: f1b2c3d4e5f6
Create Date: 2026-12-12
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2c3d4e5f6a7"
down_revision: str | None = "f1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Значения состояния зеркала — дословно §3.4 контракта ред. 2.1.
_MIRROR_STATES = ("active", "archived", "orphan_referenced")


def upgrade() -> None:
    op.execute(
        "CREATE TYPE section_mirror_state AS ENUM ("
        + ", ".join(f"'{value}'" for value in _MIRROR_STATES)
        + ")"
    )
    op.add_column(
        "project_sections",
        sa.Column(
            "mirror_state",
            postgresql.ENUM(name="section_mirror_state", create_type=False),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
    )
    rows = op.get_bind().execute(
        sa.text("SELECT count(*) FROM project_sections")
    ).scalar()
    logger.info(
        "project_sections.mirror_state: добавлена колонка, строк помечено "
        "'active' — %s",
        rows,
    )


def downgrade() -> None:
    op.drop_column("project_sections", "mirror_state")
    op.execute("DROP TYPE section_mirror_state")
    logger.info("project_sections.mirror_state: колонка и тип удалены")
