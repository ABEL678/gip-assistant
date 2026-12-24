"""G-B07: безопасный backfill `projects.organization_id` из организации владельца

Схема не меняется: `projects.organization_id` и `users.organization_id` уже
существуют (M2, `b8c9d0e1f2a3`), nullable, FK RESTRICT + индексы. Меняется
политика доступа: организация обязана быть задана и совпадать (NULL →
fail-closed, см. `domain/services/project_access.py`).

Чтобы уже существующие проекты не «потеряли» владельца-неадминистратора
после включения политики, upgrade заполняет `projects.organization_id`
**только по достоверной связи**: владелец проекта (`projects.owner_user_id`,
FK → `users.id`) — сотрудник организации (`users.organization_id IS NOT
NULL`). Такая организация и назначается проекту.

Чего миграция НЕ делает:
* не создаёт организаций и не выдумывает значения;
* не трогает проекты без владельца или с владельцем без организации —
  `organization_id` остаётся `NULL` (для не-администратора такой проект
  закрыт, видит его только `ADMIN` — осознанный fail-closed);
* не трогает уже заполненный `projects.organization_id` (явное значение
  владельца данных приоритетнее вывода);
* не меняет `users.organization_id`, членство и владельца проекта.

Downgrade намеренно не обнуляет `projects.organization_id`: заполненная
организация — легитимные данные, а код до G-B07 эту колонку в правах не
читает (значения безвредны). Обнулить «только backfill» невозможно: после
upgrade отличить выведенное значение от явно назначенного нельзя, и откат
стёр бы легитимные назначения. Схема при downgrade не меняется.

Revision ID: e0b7c1d2a3f4
Revises: d9e0f1a2b3c4 (head волны 0/G-B05/G-B06)
Create Date: 2026-12-23
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e0b7c1d2a3f4"
down_revision: str | Sequence[str] | None = "d9e0f1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger(__name__)

_BACKFILL = sa.text(
    "UPDATE projects p SET organization_id = u.organization_id "
    "FROM users u "
    "WHERE p.organization_id IS NULL "
    "  AND p.owner_user_id = u.id "
    "  AND u.organization_id IS NOT NULL"
)

_NULL_AFTER = sa.text(
    "SELECT count(*) FROM projects WHERE organization_id IS NULL"
)
_TOTAL = sa.text("SELECT count(*) FROM projects")


def _scalar(sql: sa.TextClause) -> int:
    return op.get_bind().execute(sql).scalar_one()


def upgrade() -> None:
    bind = op.get_bind()
    updated = bind.execute(_BACKFILL).rowcount or 0
    total = _scalar(_TOTAL)
    still_null = _scalar(_NULL_AFTER)
    # WARNING, а не INFO: штатный alembic поднимает root-логгер до WARNING,
    # поэтому числа иначе не видны в выводе; print() запрещён правилом проекта.
    logger.warning(
        "G-B07 project organization backfill: заполнено из организации "
        "владельца — %d; всего проектов — %d; осталось с organization_id "
        "NULL (fail-closed, только ADMIN) — %d",
        updated,
        total,
        still_null,
    )


def downgrade() -> None:
    # Намеренно без изменений данных и схемы — см. docstring модуля.
    logger.warning(
        "G-B07 project organization backfill downgrade: данные "
        "projects.organization_id не откатываются (легитимные значения, "
        "старый код их в правах не читает); схема не менялась"
    )
