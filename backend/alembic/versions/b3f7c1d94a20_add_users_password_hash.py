"""add users.password_hash and partial unique index on users.email

Каркас Auth (веха 6):
- `users.password_hash` — Argon2-хеш, nullable (telegram-пользователи без пароля
  валидны; вход по паролю только при непустом хэше);
- частичный уникальный индекс `uq_users_email` по `email` (NULL-email не
  конфликтуют: telegram-пользователи могут существовать без email).

Revision ID: b3f7c1d94a20
Revises: d1f3a7c95e42
Create Date: 2026-12-08 19:20:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b3f7c1d94a20'
down_revision: Union[str, None] = 'd1f3a7c95e42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('password_hash', sa.String(length=255), nullable=True),
    )
    op.create_index(
        'uq_users_email',
        'users',
        ['email'],
        unique=True,
        postgresql_where=sa.text('email IS NOT NULL'),
    )


def downgrade() -> None:
    op.drop_index(
        'uq_users_email',
        table_name='users',
        postgresql_where=sa.text('email IS NOT NULL'),
    )
    op.drop_column('users', 'password_hash')
