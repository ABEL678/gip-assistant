"""add spine_assignment (замороженный факт задания сверху, Г11)

Пакет Г11, контракт спайна ред. 2.5 §3.7; правка по аудиту 14.12.2026 (B1/M2).
Ручная миграция (не autogenerate): только additive-объекты.

**Зачем таблица.** `assigned_at` входит в факт задания на стороне СОД и
участвует в `payload_hash`. Пока момент решения вычислялся на каждый
HTTP-вызов, повтор после недоставленного ответа приносил другой хеш при том
же `external_id` → `409 idempotency_conflict`, который человек читал как
ложное «в СОД уже задано другое значение». Теперь тело задания и его момент
фиксируются один раз в `spine_assignment` и переиспользуются при повторах.

**Зачем `outcome`.** В журнале вызовов (`spine_call_log.status`) лежит
HTTP-статус, а не разобранный исход: `2xx` с непонятным телом писался как
`ok` и гасил следующий повтор как «уже применено» (тихий успех). Здесь
хранится именно исход разбора ответа; повтор гасится только
`applied`/`duplicate`.

upgrade:
1. два новых PG-типа: `assignment_kind`, `assignment_outcome`;
2. `spine_assignment` (+ PK по `id`, UNIQUE по `external_id`, индексы).

Существующие таблицы и значения enum не меняются.

downgrade удаляет таблицу и оба типа; данные задания теряются — источник
истины по факту задания всё равно в СОД, а ГИП при повторном задании создаст
запись заново (новый `assigned_at` → новая версия факта, что для отката
пакета допустимо и зафиксировано здесь осознанно).

Revision ID: 7c1d9e3a5b02
Revises: f3c4d5e6a7b8
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c1d9e3a5b02"
down_revision: str | None = "f3c4d5e6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_ENUM_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "assignment_kind",
        ("object_type", "section"),
    ),
    (
        "assignment_outcome",
        (
            "applied",
            "duplicate",
            "value_already_set",
            "idempotency_conflict",
            "reason_required",
            "rejected",
            "forbidden",
            "unauthorized",
            "not_found",
            "unavailable",
            "unexpected_response",
            "skipped",
            "invalid_assignment",
        ),
    ),
)


def _enum(name: str) -> postgresql.ENUM:
    """Ссылка на созданный в этой же миграции тип (без второго CREATE TYPE)."""
    values = dict(NEW_ENUM_TYPES)[name]
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()

    for name, values in NEW_ENUM_TYPES:
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.create_table(
        "spine_assignment",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("project_code", sa.String(50), nullable=False),
        sa.Column("kind", _enum("assignment_kind"), nullable=False),
        sa.Column("value", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "assigned_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("payload_version", sa.String(50), nullable=False),
        # `NULL` — ответ ещё не разбирали; закрытым считается только
        # applied/duplicate (иначе повтор гасился бы «тихим успехом»).
        sa.Column("outcome", _enum("assignment_outcome"), nullable=True),
        sa.Column("http_status", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_unique_constraint(
        "uq_spine_assignment_external_id",
        "spine_assignment",
        ["external_id"],
    )
    op.create_index(
        "idx_spine_assignment_project",
        "spine_assignment",
        ["project_code", "created_at"],
    )
    op.create_index(
        "idx_spine_assignment_outcome",
        "spine_assignment",
        ["outcome"],
    )


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_index(
        "idx_spine_assignment_outcome", table_name="spine_assignment"
    )
    op.drop_index(
        "idx_spine_assignment_project", table_name="spine_assignment"
    )
    op.drop_table("spine_assignment")

    for name, _values in NEW_ENUM_TYPES:
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
