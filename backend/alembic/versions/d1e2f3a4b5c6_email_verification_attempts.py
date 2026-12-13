"""email_verification_tokens.attempts — счётчик неудачных вводов кода

Revision ID: d1e2f3a4b5c6
Revises: b8d1c6a4e2f7
Create Date: 2026-12-16

Зачем: подтверждение email перешло со ссылки (токен в query-URL) на короткий
код из 6 цифр. Код перебирается (10^6 вариантов), поэтому лимит попыток
обязателен. Счётчик живёт в БД, а не в памяти процесса: перезапуск не должен
обнулять лимит.

Колонка NOT NULL с server_default '0': существующие выдачи считаются
«ни одной неудачной попытки», переписывать строки не нужно.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1e2f3a4b5c6"
down_revision: str | None = "b8d1c6a4e2f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "email_verification_tokens",
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("email_verification_tokens", "attempts")
