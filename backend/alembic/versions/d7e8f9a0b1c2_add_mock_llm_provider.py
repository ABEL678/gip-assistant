"""add 'mock' to llm_provider enum (T16, R1)

Значение `mock` — детерминированный локальный провайдер dev/CI (T16).
Отдельная ревизия по прецеденту `f3c4d5e6a7b8` (enum — самая необратимая
часть пакета, изолируется от таблицы `llm_call_log`).

`ALTER TYPE ... ADD VALUE` внутри транзакции допустим с PostgreSQL 12;
добавляемое значение в этой же транзакции не используется.

Откат: PostgreSQL не умеет удалять значение enum, поэтому `downgrade`
пересоздаёт тип без `mock`. Если в `llm_settings` (или в уже существующей
по аномальному порядку отката `llm_call_log`) есть строки с `mock` —
откат отказывает с понятной ошибкой, а не теряет данные молча.

Revision ID: d7e8f9a0b1c2
Revises: c7d3e5f9a1b2
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7e8f9a0b1c2"
down_revision: str | None = "c7d3e5f9a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Значения типа без `mock` (до этой ревизии и после отката).
_PROVIDERS_WITHOUT_MOCK = ("qwen", "openai_compatible")


def upgrade() -> None:
    op.execute("ALTER TYPE llm_provider ADD VALUE IF NOT EXISTS 'mock'")


def downgrade() -> None:
    """Пересоздать тип без `mock`; при наличии строк с `mock` — отказать."""
    bind = op.get_bind()
    mock_settings = int(
        bind.execute(
            sa.text("SELECT count(*) FROM llm_settings WHERE provider::text = 'mock'")
        ).scalar()
        or 0
    )
    has_call_log = bind.execute(sa.text("SELECT to_regclass('llm_call_log')")).scalar()
    mock_logs = 0
    if has_call_log is not None:
        mock_logs = int(
            bind.execute(
                sa.text(
                    "SELECT count(*) FROM llm_call_log WHERE provider::text = 'mock'"
                )
            ).scalar()
            or 0
        )
    if mock_settings or mock_logs:
        raise RuntimeError(
            "откат значения 'mock' из типа llm_provider невозможен: "
            f"настроек llm_settings с провайдером mock — {mock_settings}, "
            f"строк llm_call_log с провайдером mock — {mock_logs}. "
            "Откат потерял бы данные; оставьте ревизию накатанной"
        )
    # Остаток аварийно прерванного отката: повторный запуск не должен падать
    # на «type llm_provider_old already exists».
    op.execute("DROP TYPE IF EXISTS llm_provider_old")
    op.execute("ALTER TYPE llm_provider RENAME TO llm_provider_old")
    op.execute(
        "CREATE TYPE llm_provider AS ENUM ("
        + ", ".join(f"'{value}'" for value in _PROVIDERS_WITHOUT_MOCK)
        + ")"
    )
    op.execute(
        "ALTER TABLE llm_settings ALTER COLUMN provider "
        "TYPE llm_provider USING provider::text::llm_provider"
    )
    if has_call_log is not None:
        op.execute(
            "ALTER TABLE llm_call_log ALTER COLUMN provider "
            "TYPE llm_provider USING provider::text::llm_provider"
        )
    op.execute("DROP TYPE llm_provider_old")
