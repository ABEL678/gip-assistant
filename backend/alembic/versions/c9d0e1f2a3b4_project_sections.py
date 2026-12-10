"""project sections (M3, пакет R1.3): project_sections + project_member_sections

Подзадача R1.3 пакета «модель ролей» (план `_analysis/plan_roles_v3.md`,
§4.1 → M3). Раздел становится **сущностью проекта** (данными), а не константой
кода в `backlog_item_service.SECTION_CODE_REGISTRY`; 19 кодов ПП № 87
переехали в `domain/value_objects/section_presets.py` и играют роль
стартового набора (сид — подзадача R1.5).

upgrade:
1. таблица `project_sections`: `id UUID PK`, `project_id` FK → `projects.id`
   `ON DELETE CASCADE`, `code VARCHAR(20) NOT NULL`, `name VARCHAR(255)
   NOT NULL`, `order INTEGER NOT NULL DEFAULT 0`, `created_at`, `updated_at`;
   `UNIQUE(project_id, code)` (код уникален в проекте), технический
   `UNIQUE(id, project_id)` — опора составных FK, индекс
   `(project_id, order)`, CHECK «пустой код/название запрещён»;
2. таблица `project_member_sections` (DDL обеих таблиц — в одной ревизии по
   §4.1 плана; репозиторий и сервис выдачи дисциплин — подзадача R1.4):
   `id UUID PK`, `project_id`, `project_member_id`, `project_section_id`,
   `created_at`; `UNIQUE(project_member_id, project_section_id)`, индекс
   `(project_section_id)`, составные FK
   `(project_member_id, project_id)` → `project_members(id, project_id)` и
   `(project_section_id, project_id)` → `project_sections(id, project_id)`,
   оба `ON DELETE CASCADE`.

**Данные не заполняются.** Наполнение разделов (пресет + фактические коды
проектов) — подзадача R1.5: сид идемпотентен и запускается отдельно, поэтому
миграция остаётся чистой DDL и не зависит от состояния данных владельца.
Составные FK `(project_id, section_code)` в `backlog_items`, `tasks`,
`cross_tasks`, `documents` — отдельная ревизия M4 (подзадача R1.6): там же
предпроверка «сирот».

downgrade удаляет `project_member_sections` и `project_sections`. Разделы и
связи теряются, но собираются детерминированно повторным `upgrade` + сидом;
ручные правки `name`/`order` при откате необратимы (зафиксировано в
`docs/context/TASKS.md`). Колонки `section_code` в фактах не затрагиваются:
они строки и от этой ревизии не зависят.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9d0e1f2a3b4"
down_revision: str | None = "b8c9d0e1f2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "project_sections",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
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
            "code",
            name="uq_project_sections_project_code",
        ),
        sa.UniqueConstraint("id", "project_id", name="uq_project_sections_id_project"),
        sa.CheckConstraint(
            "btrim(code) <> ''",
            name="ck_project_sections_code_not_blank",
        ),
        sa.CheckConstraint(
            "btrim(name) <> ''",
            name="ck_project_sections_name_not_blank",
        ),
    )
    op.create_index(
        "ix_project_sections_project_order",
        "project_sections",
        ["project_id", "order"],
    )

    op.create_table(
        "project_member_sections",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", sa.UUID(as_uuid=True), nullable=False),
        sa.Column("project_member_id", sa.UUID(as_uuid=True), nullable=False),
        sa.Column("project_section_id", sa.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_member_id", "project_id"],
            ["project_members.id", "project_members.project_id"],
            name="fk_project_member_sections_member_id_project",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_section_id", "project_id"],
            ["project_sections.id", "project_sections.project_id"],
            name="fk_project_member_sections_section_id_project",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "project_member_id",
            "project_section_id",
            name="uq_project_member_sections_member_section",
        ),
    )
    op.create_index(
        "ix_project_member_sections_section",
        "project_member_sections",
        ["project_section_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_project_member_sections_section",
        table_name="project_member_sections",
    )
    op.drop_table("project_member_sections")

    op.drop_index(
        "ix_project_sections_project_order",
        table_name="project_sections",
    )
    op.drop_table("project_sections")
