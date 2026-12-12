"""spine_contract += 'K6' — журнал вызовов учится заданию сверху (пакет Г11)

Контракт спайна ред. 2.5 §3.7 вводит **исходящий** поток ГИП → СОД «задание
сверху» (тип объекта проекта либо раздел/марка вне набора). Схема сообщения —
`k6-assignment-v1`, поэтому вызов ходит через тот же `SpineCallService`, что и
К1/К2, и пишет строку в `spine_call_log`. Колонка `spine_call_log.contract` —
PostgreSQL enum `spine_contract` с шестью значениями К0–К5; значение `K6`
обязано появиться в типе раньше первого вызова, иначе вставка падает
`InvalidTextRepresentation` (500) уже после сетевого запроса.

Почему отдельная ревизия (тот же довод, что у `f1b2c3d4e5f6_spine_contract_k0`):
изменение типа — самая необратимая часть пакета (удалить значение из enum в
PostgreSQL нельзя), изолированная ревизия откатывается независимо от кода.

Тип `spine_contract` используется **тремя** таблицами (`spine_call_log`,
`spine_outbox`, `stage_progress`), `ALTER TYPE … ADD VALUE` затрагивает все
сразу — это и нужно: контракт один на контур.

`ALTER TYPE … ADD VALUE` внутри транзакции разрешён с PostgreSQL 12;
добавляемое значение не используется в этой же транзакции, поэтому ограничение
«нельзя использовать значение до COMMIT» не нарушается.

Откат: PostgreSQL не умеет удалять значение enum, поэтому `downgrade`
пересоздаёт тип без `K6`. Если в журнале уже есть строки с `K6` — откат
**отказывает** с понятной ошибкой, а не теряет данные молча.

Revision ID: f3c4d5e6a7b8
Revises: f2c3d4e5f6a7
Create Date: 2026-12-15
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3c4d5e6a7b8"
down_revision: str | None = "f2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Значения типа до этой ревизии (и после отката).
_CONTRACTS_WITHOUT_K6 = ("K0", "K1", "K2", "K3", "K4", "K5")

#: Все таблицы, чьи колонки используют тип `spine_contract`.
_USING_COLUMNS = (
    ("spine_call_log", "contract"),
    ("spine_outbox", "contract"),
    ("stage_progress", "contract"),
)

_K6_ROWS_SQL = sa.text(
    "SELECT (SELECT count(*) FROM spine_call_log WHERE contract::text = 'K6') "
    "+ (SELECT count(*) FROM spine_outbox WHERE contract::text = 'K6') "
    "+ (SELECT count(*) FROM stage_progress WHERE contract::text = 'K6')"
)


def upgrade() -> None:
    op.execute("ALTER TYPE spine_contract ADD VALUE IF NOT EXISTS 'K6'")
    logger.info("spine_contract: добавлено значение K6")


def downgrade() -> None:
    """Пересоздать тип без `K6`; при наличии строк с `K6` — отказать."""
    bind = op.get_bind()
    k6_rows = int(bind.execute(_K6_ROWS_SQL).scalar() or 0)
    if k6_rows:
        raise RuntimeError(
            "откат значения 'K6' из типа spine_contract невозможен: "
            f"строк с контрактом K6 в таблицах контура — {k6_rows}. "
            "Откат потерял бы данные журнала; оставьте ревизию накатанной"
        )
    # Остаток аварийно прерванного отката: без этой строки повторный запуск
    # упал бы на «type spine_contract_old already exists» (аудит Г11, I1).
    op.execute("DROP TYPE IF EXISTS spine_contract_old")
    op.execute("ALTER TYPE spine_contract RENAME TO spine_contract_old")
    op.execute(
        "CREATE TYPE spine_contract AS ENUM ("
        + ", ".join(f"'{value}'" for value in _CONTRACTS_WITHOUT_K6)
        + ")"
    )
    for table, column in _USING_COLUMNS:
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN {column} "
            "TYPE spine_contract USING "
            f"{column}::text::spine_contract"
        )
    op.execute("DROP TYPE spine_contract_old")
    logger.info("spine_contract: значение K6 удалено (тип пересоздан)")
