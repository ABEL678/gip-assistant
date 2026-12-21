"""G-B02: журнал вызовов LLM `llm_call_logs` (FR-9/FR-24, И4/И8)

Новая append-only таблица `llm_call_logs`: одна строка на каждую попытку
вызова LLM (успех, ошибка, отказ светофора/политики, остановка). Хранятся
только метаданные (correlation_id, purpose, проект/задача, провайдер/модель,
классификация, версии промпта/скилла/шага, токены, cost_est/cost_status,
latency_ms, статус, policy/reason_code/error_code, created_at). Сырые
prompt/response и ключи НЕ хранятся.

`project_id`/`task_id` — без внешнего ключа осознанно: журнал должен
переживать удаление проекта/задачи (аудит, будущая передача трасс в СОД).

Типы PostgreSQL: `llm_call_status` ('success','error','denied','stopped') и
`llm_call_cost_status` ('known','unknown'). Downgrade удаляет таблицу и оба
типа — миграция обратима.

Миграция только файлом: на dev-базе не применялась (БД в окружении
исполнителя недоступна), накат — отдельным шагом владельца
(`alembic upgrade head` из `backend/`).

Revision ID: b7c1d2e3f4a5
Revises: 8f2a4c6d1b90
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b7c1d2e3f4a5"
down_revision: str | Sequence[str] | None = "8f2a4c6d1b90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CALL_STATUS_ENUM = sa.Enum(
    "success",
    "error",
    "denied",
    "stopped",
    name="llm_call_status",
    create_type=False,
)
_COST_STATUS_ENUM = sa.Enum(
    "known",
    "unknown",
    name="llm_call_cost_status",
    create_type=False,
)


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE llm_call_status AS ENUM
                ('success', 'error', 'denied', 'stopped');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE llm_call_cost_status AS ENUM ('known', 'unknown');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.create_table(
        "llm_call_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column(
            "purpose",
            sa.String(length=100),
            nullable=False,
            server_default=sa.text("'unspecified'"),
        ),
        sa.Column(
            "project_id", postgresql.UUID(as_uuid=True), nullable=True
        ),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("classification", sa.String(length=20), nullable=True),
        sa.Column("prompt_version", sa.String(length=100), nullable=True),
        sa.Column("skill_version", sa.String(length=100), nullable=True),
        sa.Column("step", sa.String(length=100), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_est", sa.Numeric(14, 6), nullable=True),
        sa.Column(
            "cost_status",
            _COST_STATUS_ENUM,
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
        sa.Column(
            "latency_ms",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("status", _CALL_STATUS_ENUM, nullable=False),
        sa.Column("policy", sa.String(length=64), nullable=True),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "latency_ms >= 0", name="ck_llm_call_logs_latency_nonneg"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_llm_call_logs_project_created",
        "llm_call_logs",
        ["project_id", "created_at"],
    )
    op.create_index(
        "idx_llm_call_logs_correlation",
        "llm_call_logs",
        ["correlation_id"],
    )
    op.create_index(
        "idx_llm_call_logs_created",
        "llm_call_logs",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_llm_call_logs_created", table_name="llm_call_logs"
    )
    op.drop_index(
        "idx_llm_call_logs_correlation", table_name="llm_call_logs"
    )
    op.drop_index(
        "idx_llm_call_logs_project_created", table_name="llm_call_logs"
    )
    op.drop_table("llm_call_logs")
    op.execute("DROP TYPE IF EXISTS llm_call_status")
    op.execute("DROP TYPE IF EXISTS llm_call_cost_status")
