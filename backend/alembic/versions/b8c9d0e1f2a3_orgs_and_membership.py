"""orgs and membership (M2, пакет R1.2): organizations, организации у users/projects, project_members

Подзадача R1.2 пакета «модель ролей» (план `_analysis/plan_roles_v3.md`, §4.1 → M2).

upgrade:
1. таблица `organizations` (решение D1: только схема, без UI-справочника);
2. `users.organization_id` — `UUID NULL`, FK → `organizations.id`
   `ON DELETE RESTRICT`, индекс;
3. `projects.organization_id` — то же;
4. таблица `project_members` (решение D2: членство параллельно с
   `owner_user_id`; колонки `section_codes` нет — дисциплины будут join-таблицей
   в R1.4): `UNIQUE(project_id, user_id)`, технический `UNIQUE(id, project_id)`
   для составных FK следующих шагов, частичный `UNIQUE(project_id)
   WHERE role_in_project = 'gip'`, `CHECK` по трём кодам роли, индекс `(user_id)`;
5. backfill: `projects.owner_user_id IS NOT NULL` → строка членства
   `project_members(role_in_project='gip')`;
6. счётчики в лог + отказ, если после backfill остались проекты с владельцем
   без членства или число ГИПов не совпало с числом владельцев (иначе
   расхождение всплыло бы уже на проверках прав и было бы неотличимо от бага).

`projects.owner_user_id` **не меняется** (пока не удалён — правилу П-1 пакета:
любой путь смены владельца пишет и колонку, и членство).

downgrade удаляет `project_members`, обе колонки организации и саму
`organizations`. Данные членства теряются, но `owner_user_id` не менялся —
откат безопасен: повторный `upgrade` восстановит членства из владельцев.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-10
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8c9d0e1f2a3"
down_revision: str | None = "a7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger(__name__)

_ROLE_CHECK = "role_in_project IN ('gip', 'group_lead', 'observer')"


def _scalar(sql: str) -> int:
    """Выполнить `SELECT count(*)` и вернуть число (для отчёта и проверки)."""
    return op.get_bind().execute(sa.text(sql)).scalar_one()


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.add_column(
        "users",
        sa.Column("organization_id", sa.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_users_organization_id",
        "users",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_users_organization_id", "users", ["organization_id"])

    op.add_column(
        "projects",
        sa.Column("organization_id", sa.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_projects_organization_id",
        "projects",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_projects_organization_id", "projects", ["organization_id"])

    op.create_table(
        "project_members",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role_in_project", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "project_id",
            "user_id",
            name="uq_project_members_project_user",
        ),
        sa.UniqueConstraint("id", "project_id", name="uq_project_members_id_project"),
        sa.CheckConstraint(_ROLE_CHECK, name="ck_project_members_role_valid"),
    )
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])
    op.create_index(
        "uq_project_members_one_gip",
        "project_members",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("role_in_project = 'gip'"),
    )

    # `gen_random_uuid()` — ядро PostgreSQL 13+ (pgcrypto больше не нужен).
    bind = op.get_bind()
    inserted = bind.execute(
        sa.text(
            "INSERT INTO project_members (id, project_id, user_id, role_in_project) "
            "SELECT gen_random_uuid(), p.id, p.owner_user_id, 'gip' "
            "FROM projects p WHERE p.owner_user_id IS NOT NULL"
        )
    ).rowcount or 0

    owners = _scalar("SELECT count(*) FROM projects WHERE owner_user_id IS NOT NULL")
    gips = _scalar("SELECT count(*) FROM project_members WHERE role_in_project = 'gip'")
    orphans = _scalar(
        "SELECT count(*) FROM projects p "
        "WHERE p.owner_user_id IS NOT NULL AND NOT EXISTS ("
        "  SELECT 1 FROM project_members m "
        "  WHERE m.project_id = p.id AND m.role_in_project = 'gip'"
        ")"
    )
    handled_elsewhere = _scalar(
        "SELECT count(*) FROM project_members WHERE role_in_project <> 'gip'"
    )
    # WARNING, а не INFO: штатный `alembic` поднимает root-логгер до WARNING,
    # поэтому числа иначе не видны в выводе; print() запрещён правилом проекта.
    logger.warning(
        "M2 orgs_and_membership: членств создано из owner_user_id — %d; "
        "проектов с владельцем — %d; строк role_in_project='gip' — %d; "
        "прочих членств — %d; проектов без членства при наличии владельца — %d",
        inserted,
        owners,
        gips,
        handled_elsewhere,
        orphans,
    )
    if orphans or gips != owners:
        raise RuntimeError(
            "backfill членства неполон: проектов с владельцем "
            f"{owners}, строк role_in_project='gip' {gips}, без членства {orphans}. "
            "Данные требуют решения владельца"
        )


def downgrade() -> None:
    op.drop_table("project_members")

    op.drop_index("ix_projects_organization_id", table_name="projects")
    op.drop_constraint("fk_projects_organization_id", "projects", type_="foreignkey")
    op.drop_column("projects", "organization_id")

    op.drop_index("ix_users_organization_id", table_name="users")
    op.drop_constraint("fk_users_organization_id", "users", type_="foreignkey")
    op.drop_column("users", "organization_id")

    op.drop_table("organizations")
