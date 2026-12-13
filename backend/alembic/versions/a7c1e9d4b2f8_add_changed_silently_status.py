"""add changed_silently to verification_status enum

DOMAIN.md §4.4.1: пятый статус проверки — «изменено молча»
(`changed_silently`). До шага в коде было только четыре значения,
поэтому правило «изменено молча ≠ принято» было невыразимо.

Revision ID: a7c1e9d4b2f8
Revises: e2f3a4b5c6d7
Create Date: 16.12.2026
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a7c1e9d4b2f8"
down_revision: str | Sequence[str] | None = "e2f3a4b5c6d7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавить значение enum. IF NOT EXISTS — шаг идемпотентен."""
    # PostgreSQL не разрешает ALTER TYPE ... ADD VALUE внутри транзакции
    # на части версий — нужен autocommit-блок.
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE verification_status "
            "ADD VALUE IF NOT EXISTS 'changed_silently'"
        )


def downgrade() -> None:
    """Откат: данные переводятся в `requires_check`, значение enum остаётся.

    PostgreSQL не умеет удалять значение enum, поэтому тип остаётся
    пятизначным — вернуть его к четырём значениям можно только
    пересозданием типа (вне рамок этого шага). Но данные откат
    **приводит к старому набору**: без этого прежний код, читая цель со
    статусом `changed_silently`, упал бы на `LookupError`. По смыслу
    `requires_check` — ближайший из старых статусов: «требуется проверка».
    """
    op.execute(
        "UPDATE goals SET verification_status = 'requires_check' "
        "WHERE verification_status = 'changed_silently'"
    )

