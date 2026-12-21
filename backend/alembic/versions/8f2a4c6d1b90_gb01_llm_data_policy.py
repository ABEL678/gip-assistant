"""G-B01: fail-closed светофор данных LLM (FR-13/152-ФЗ)

Изменения схемы:

* `projects.data_security_level` — снимается `NOT NULL` и `server_default
  'green'`: «не задан» хранится как NULL и означает отказ светофора
  (fail-closed). Существующие значения `green` обнуляются: прежний `green`
  был значением по умолчанию для всех проектов и не отличим от явного
  выбора, поэтому доверять ему как классификации нельзя — проект требует
  явной классификации заново. `yellow`/`red` сохраняются как есть.
* `llm_settings.placement` — явное размещение провайдера (`local`/`external`,
  PostgreSQL enum `llm_provider_placement`). NULL — не задано: светофор
  выводит локальность из фактического `base_url` (петлевой/локальный хост →
  local, иначе external) и применяет те же fail-closed правила.

Обратимость (`downgrade`): NULL-уровни заполняются прежним `'green'`,
колонка снова `NOT NULL` + `server_default 'green'`; `placement` и тип
`llm_provider_placement` удаляются. Тип `data_security_level` не меняется
(только список значений green/yellow/red), поэтому ALTER TYPE не нужен.

Миграция только файлом: на dev-базе не применялась (БД в окружении
исполнителя недоступна), накат — отдельным шагом владельца
(`alembic upgrade head` из `backend/`).

Revision ID: 8f2a4c6d1b90
Revises: c7d3e5f9a1b2
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8f2a4c6d1b90"
down_revision: str | Sequence[str] | None = "c7d3e5f9a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SECURITY_LEVEL_ENUM = sa.Enum(
    "green",
    "yellow",
    "red",
    name="data_security_level",
    create_type=False,
)


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE llm_provider_placement AS ENUM ('local', 'external');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.add_column(
        "llm_settings",
        sa.Column(
            "placement",
            sa.Enum(
                "local",
                "external",
                name="llm_provider_placement",
                create_type=False,
            ),
            nullable=True,
        ),
    )
    op.alter_column(
        "projects",
        "data_security_level",
        existing_type=_SECURITY_LEVEL_ENUM,
        nullable=True,
        server_default=None,
    )
    # Прежний green был значением по умолчанию — доверять ему нельзя.
    op.execute(
        "UPDATE projects SET data_security_level = NULL "
        "WHERE data_security_level = 'green'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE projects SET data_security_level = 'green' "
        "WHERE data_security_level IS NULL"
    )
    op.alter_column(
        "projects",
        "data_security_level",
        existing_type=_SECURITY_LEVEL_ENUM,
        nullable=False,
        server_default=sa.text("'green'"),
    )
    op.drop_column("llm_settings", "placement")
    op.execute("DROP TYPE IF EXISTS llm_provider_placement")
