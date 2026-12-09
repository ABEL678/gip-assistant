"""add full auth: users.is_admin, projects.owner_user_id, revoked_tokens

Шаг 6.1 (план `docs/tasks/6.1_plan.md` ред. 4). Ручная миграция:
additive-колонки + одна новая таблица + backfill администратора.

upgrade:
1. `users.is_admin` (boolean NOT NULL DEFAULT false);
2. backfill: первый пользователь с `role='GIP'` становится админом;
3. `projects.owner_user_id` (nullable, FK users ON DELETE RESTRICT, индекс);
4. backfill: все legacy-проекты (`owner_user_id IS NULL`) — первому админу;
5. `revoked_tokens` (jti PK, user_id FK, token_type, expires_at, revoked_at,
   reason) + индекс `expires_at`.

downgrade удаляет таблицу/колонки; данные backfill не восстанавливаются
(это осознанное ограничение, фиксируется в `TASKS.md` §4).

Revision ID: e6a7b8c9d0e1
Revises: d5f6a7b8c9d0
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6a7b8c9d0e1"
down_revision: str | None = "d5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.execute(
        """
        UPDATE users
        SET is_admin = true
        WHERE id = (
            SELECT id FROM users
            WHERE role = 'GIP'
            ORDER BY created_at
            LIMIT 1
        )
        """
    )

    op.add_column(
        "projects",
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_projects_owner_user_id_users",
        "projects",
        "users",
        ["owner_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_projects_owner_user_id",
        "projects",
        ["owner_user_id"],
        unique=False,
    )
    op.execute(
        """
        UPDATE projects
        SET owner_user_id = (
            SELECT id FROM users
            WHERE is_admin = true
            ORDER BY created_at
            LIMIT 1
        )
        WHERE owner_user_id IS NULL
        """
    )

    op.create_table(
        "revoked_tokens",
        sa.Column("jti", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_type", sa.String(length=10), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=50), nullable=True),
    )
    op.create_index(
        "ix_revoked_tokens_expires_at",
        "revoked_tokens",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_revoked_tokens_expires_at", table_name="revoked_tokens")
    op.drop_table("revoked_tokens")
    op.drop_index("ix_projects_owner_user_id", table_name="projects")
    op.drop_constraint(
        "fk_projects_owner_user_id_users", "projects", type_="foreignkey"
    )
    op.drop_column("projects", "owner_user_id")
    op.drop_column("users", "is_admin")
