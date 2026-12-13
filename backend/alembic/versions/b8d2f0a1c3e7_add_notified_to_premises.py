"""add notified to premises

Признак `Premise.notified` — «последнее изменение доказательства доведено до
исполнителя» (DOMAIN.md §4.4.1, «изменено молча ≠ принято»). Без него правка
`Premise.data` всегда давала только `changed_silently`, а `requires_check`
в живом потоке был недостижим: снятие сигнала «изменено молча» требовало
перепроверки вердикта, но не имело входа «изменение доведено / исполнитель
ознакомлен».

Миграция аддитивная и обратимая:
- upgrade добавляет колонку `notified boolean NOT NULL DEFAULT true`.
  `server_default` нужен, чтобы существующие строки (изменений по ним ещё не
  было) не требовали backfill и чтобы добавление колонки не блокировало таблицу;
  дальше значение ведёт приложение (`PremiseService.update` ставит false при
  правке доказательства, `acknowledge_change` — true).
- downgrade удаляет колонку (теряется только сам признак, доказательства не
  затрагиваются).

Revision ID: b8d2f0a1c3e7
Revises: a7c1e9d4b2f8
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d2f0a1c3e7"
down_revision: str | Sequence[str] | None = "a7c1e9d4b2f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавить `premises.notified` (default true — непокрытых изменений нет)."""
    op.add_column(
        "premises",
        sa.Column(
            "notified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    """Убрать `premises.notified` (признак, не доказательство)."""
    op.drop_column("premises", "notified")
