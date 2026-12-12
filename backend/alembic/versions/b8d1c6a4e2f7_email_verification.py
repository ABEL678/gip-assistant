"""email-подтверждение (задача 6.1a): users.email_verified_at + таблица токенов

До старта пилота (TASKS.md §3, «Email-подтверждение», 6.1a) адрес регистрации
не проверялся ничем: `POST /api/auth/register` создавал пользователя сразу
рабочим. Шаг добавляет факт подтверждения (`users.email_verified_at`) и
одноразовые токены подтверждения (`email_verification_tokens`).

Почему отдельная таблица, а не колонки `users`: `UserRepository.save()`
пишет доменного `User` через `merge()`, и колонка-токен в `users`
сбрасывалась бы в NULL любым сохранением без токена — висящее подтверждение
отменялось бы молча. Журнал выдач заодно различает «протухла» и «использована».

Приведение существующих строк не требуется: `email_verified_at` nullable,
у уже зарегистрированных пользователей остаётся NULL (неподтверждённый
адрес), токенов у них нет — таблица создаётся пустой.

Revision ID: b8d1c6a4e2f7
Revises: a4d5e6f7b8c9
Create Date: 2026-12-15 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b8d1c6a4e2f7'
down_revision: Union[str, None] = 'a4d5e6f7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('email_verified_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'email_verification_tokens',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'], ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'uq_email_verification_tokens_token_hash',
        'email_verification_tokens',
        ['token_hash'],
        unique=True,
    )
    op.create_index(
        'ix_email_verification_tokens_user_id',
        'email_verification_tokens',
        ['user_id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        'ix_email_verification_tokens_user_id',
        table_name='email_verification_tokens',
    )
    op.drop_index(
        'uq_email_verification_tokens_token_hash',
        table_name='email_verification_tokens',
    )
    op.drop_table('email_verification_tokens')
    op.drop_column('users', 'email_verified_at')
