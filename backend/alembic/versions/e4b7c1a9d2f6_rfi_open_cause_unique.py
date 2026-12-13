"""unique open rfi per cause (И-4 аудита RFI-предложения)

Гарантия уровня БД: по одной причине (цель или решение) может быть только
один **открытый** RFI. Серверная дедупликация (`RfiProposalService`,
шаг 4.1) подавляет предложение при наличии открытого RFI, но два
параллельных подтверждения (две вкладки, двойной клик) проходят её
одновременно и создают дубль; закрытые/зарегистрированные RFI новый
запрос информации не блокируют, поэтому индекс частичный.

`rfi_state` при `is_rfi = true` — NOT NULL (ограничение `ck_tasks_rfi_state`),
поэтому `NULL`-строк в предикате нет; `NULL`-причины исключены явно
(у обычной задачи RFI-причин нет, у RFI ровно одна — `ck_tasks_rfi_cause`).

Миграция только файлом: на dev не накатывалась. Если в базе уже есть
дубли открытых RFI по одной причине, `CREATE UNIQUE INDEX` упадёт —
такие строки нужно сначала закрыть (или перевести в `registered`),
и только затем накатывать.

Revision ID: e4b7c1a9d2f6
Revises: b8d2f0a1c3e7
Create Date: 2026-12-15
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e4b7c1a9d2f6"
down_revision: str | Sequence[str] | None = "b8d2f0a1c3e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_tasks_rfi_open_cause_goal",
        "tasks",
        ["rfi_cause_goal_id"],
        unique=True,
        postgresql_where=(
            "is_rfi = true AND rfi_cause_goal_id IS NOT NULL "
            "AND rfi_state NOT IN ('closed', 'registered')"
        ),
    )
    op.create_index(
        "uq_tasks_rfi_open_cause_decision",
        "tasks",
        ["rfi_cause_decision_id"],
        unique=True,
        postgresql_where=(
            "is_rfi = true AND rfi_cause_decision_id IS NOT NULL "
            "AND rfi_state NOT IN ('closed', 'registered')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_tasks_rfi_open_cause_decision", table_name="tasks")
    op.drop_index("uq_tasks_rfi_open_cause_goal", table_name="tasks")
