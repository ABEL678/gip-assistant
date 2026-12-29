"""Таблицы CDE-tracker (`cde_*`, change cde-tracker).

CDE-tracker — часть ГИП-Ассистента: та же PostgreSQL-БД, что и проекты
ГИП-Ассистента. Все таблицы привязаны к проекту (`project_id` → projects.id,
ON DELETE CASCADE). Перенос данных и структуры vitro-tracker (SQLite):
листы/ревизии, замечания с категорией и optimistic-lock версией, комплекты,
снимки статусов/сводки, план выдачи (комплекты, чертежи, журнал загрузок),
журнал синхронизаций, правило исключения листов.

Имена с префиксом `cde_`, т.к. `documents` в ГИП-Ассистенте уже занято
ГОСТ-документами. Обратима (drop table).

Revision ID: c9e1a7b3d542
Revises: b1c2d3e4f5a6
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c9e1a7b3d542"
down_revision: str | Sequence[str] | None = "b1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _project_col() -> sa.Column:
    return sa.Column(
        "project_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "cde_sheets",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        _project_col(),
        sa.Column("source", sa.String(20), nullable=False, server_default="vitrocad"),
        sa.Column("leaf", sa.Text(), nullable=False, server_default=""),
        sa.Column("discipline", sa.Text(), nullable=True),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("complex", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("revision", sa.Text(), nullable=True),
        sa.Column("dir_ref", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("status_date", sa.Text(), nullable=True),
        sa.Column("sheet_number", sa.Text(), nullable=True),
        sa.Column("vitro_guid", sa.String(100), nullable=True),
        sa.Column("vitro_version", sa.Integer(), nullable=True),
        sa.Column("send_date", sa.Text(), nullable=True),
        sa.Column("workflow_id", sa.BigInteger(), nullable=True),
    )
    op.create_index("idx_cde_sheets_project", "cde_sheets", ["project_id"])
    op.create_index(
        "idx_cde_sheets_project_complex", "cde_sheets", ["project_id", "complex"]
    )
    op.create_index("idx_cde_sheets_discipline", "cde_sheets", ["discipline"])
    op.create_index("idx_cde_sheets_guid", "cde_sheets", ["vitro_guid"])

    op.create_table(
        "cde_kits",
        _project_col(),
        sa.Column("code", sa.String(200), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("discipline", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("project_id", "code"),
    )

    op.create_table(
        "cde_comments",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        _project_col(),
        sa.Column("doc_id", sa.BigInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("created", sa.Text(), nullable=True),
        sa.Column("fix_date", sa.Text(), nullable=True),
        sa.Column("category", sa.Text(), nullable=True),
        sa.Column("category_date", sa.Text(), nullable=True),
        sa.Column("category_user", sa.Text(), nullable=True),
        sa.Column(
            "category_version", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("category_updated_at", sa.Text(), nullable=True),
        sa.Column("vitro_group_num", sa.Float(), nullable=True),
        sa.Column("vitro_group_id", sa.String(100), nullable=True),
    )
    op.create_index("idx_cde_comments_project", "cde_comments", ["project_id"])
    op.create_index("idx_cde_comments_doc", "cde_comments", ["doc_id"])
    op.create_index("idx_cde_comments_status", "cde_comments", ["status"])
    op.create_index("idx_cde_comments_category", "cde_comments", ["category"])

    op.create_table(
        "cde_history_status",
        _project_col(),
        sa.Column("snapshot_date", sa.String(32), nullable=False),
        sa.Column("comment_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("complex", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("project_id", "snapshot_date", "comment_id"),
    )
    op.create_index(
        "idx_cde_history_status_complex",
        "cde_history_status",
        ["project_id", "complex"],
    )

    op.create_table(
        "cde_history_summary",
        _project_col(),
        sa.Column("snapshot_date", sa.String(32), nullable=False),
        sa.Column("complex", sa.String(200), nullable=False),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("closed", sa.Integer(), nullable=True),
        sa.Column("completed", sa.Integer(), nullable=True),
        sa.Column("annulled", sa.Integer(), nullable=True),
        sa.Column("active", sa.Integer(), nullable=True),
        sa.Column("percent", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("project_id", "snapshot_date", "complex"),
    )

    op.create_table(
        "cde_plan_kits",
        _project_col(),
        sa.Column("code", sa.String(200), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("discipline", sa.Text(), nullable=True),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("plan_status", sa.Text(), nullable=True),
        sa.Column("due_date", sa.Text(), nullable=True),
        sa.Column("due_comment", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("project_id", "code"),
    )

    op.create_table(
        "cde_plan_drawings",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _project_col(),
        sa.Column("kit_code", sa.Text(), nullable=True),
        sa.Column("sheet_no", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("discipline", sa.Text(), nullable=True),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("qty", sa.Integer(), nullable=True),
        sa.Column("planned_date", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("source_file", sa.Text(), nullable=True),
        sa.Column("uploaded_at", sa.Text(), nullable=True),
        sa.Column("uploaded_by", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_cde_plan_drawings_kit", "cde_plan_drawings", ["project_id", "kit_code"]
    )

    op.create_table(
        "cde_plan_upload_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _project_col(),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("uploaded_by", sa.String(200), nullable=True),
        sa.Column("filename", sa.Text(), nullable=True),
        sa.Column("kind", sa.String(50), nullable=True),
        sa.Column("rows", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="OK"),
        sa.Column("message", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_cde_plan_upload_log_project", "cde_plan_upload_log", ["project_id"]
    )

    op.create_table(
        "cde_sync_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _project_col(),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source", sa.String(30), nullable=False, server_default="vitrocad"),
        sa.Column(
            "mode", sa.String(20), nullable=False, server_default="incremental"
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="OK"),
        sa.Column("created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("changed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "insecure_tls", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("message", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_cde_sync_log_started", "cde_sync_log", ["project_id", "started_at"]
    )

    op.create_table(
        "cde_ui_exclusions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        _project_col(),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("value", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(200), nullable=True),
        sa.UniqueConstraint(
            "project_id", "kind", "value", name="uq_cde_ui_exclusions_project"
        ),
    )


def downgrade() -> None:
    op.drop_table("cde_ui_exclusions")
    op.drop_index("idx_cde_sync_log_started", table_name="cde_sync_log")
    op.drop_table("cde_sync_log")
    op.drop_index("idx_cde_plan_upload_log_project", table_name="cde_plan_upload_log")
    op.drop_table("cde_plan_upload_log")
    op.drop_index("idx_cde_plan_drawings_kit", table_name="cde_plan_drawings")
    op.drop_table("cde_plan_drawings")
    op.drop_table("cde_plan_kits")
    op.drop_table("cde_history_summary")
    op.drop_index("idx_cde_history_status_complex", table_name="cde_history_status")
    op.drop_table("cde_history_status")
    op.drop_index("idx_cde_comments_category", table_name="cde_comments")
    op.drop_index("idx_cde_comments_status", table_name="cde_comments")
    op.drop_index("idx_cde_comments_doc", table_name="cde_comments")
    op.drop_index("idx_cde_comments_project", table_name="cde_comments")
    op.drop_table("cde_comments")
    op.drop_table("cde_kits")
    op.drop_index("idx_cde_sheets_guid", table_name="cde_sheets")
    op.drop_index("idx_cde_sheets_discipline", table_name="cde_sheets")
    op.drop_index("idx_cde_sheets_project_complex", table_name="cde_sheets")
    op.drop_index("idx_cde_sheets_project", table_name="cde_sheets")
    op.drop_table("cde_sheets")
