"""spine_contract += 'K0' — журнал вызовов учится К0 (шаг Г5)

Контракт ред. 2.1 вводит К0 как **два pull-ресурса** СОД → ГИП: К0-a (состав
разделов проекта) и К0-b (пресет-образец). Оба ходят через `SpineCallService`,
который пишет одну строку журнала на попытку, а `spine_call_log.contract` —
PostgreSQL enum `spine_contract` с пятью значениями К1–К5. Значение `K0`
обязано появиться в типе раньше первого вызова, иначе вставка падает
`InvalidTextRepresentation` (500) уже после сетевого запроса.

Почему отдельная ревизия: изменение типа — самая необратимая часть пакета
(удалить значение из enum в PostgreSQL нельзя). Изолированная ревизия позволяет
откатить её независимо от колонок зеркала.

Тип `spine_contract` используется **тремя** таблицами (`spine_call_log`,
`spine_outbox`, `stage_progress`), `ALTER TYPE … ADD VALUE` затрагивает все
сразу — это и нужно: контракт один на контур.

`ALTER TYPE … ADD VALUE` внутри транзакции разрешён с PostgreSQL 12 (на живой
базе 15.19); добавляемое значение не используется в этой же транзакции, поэтому
ограничение «нельзя использовать значение до COMMIT» не нарушается.

Откат: PostgreSQL не умеет удалять значение enum, поэтому `downgrade`
пересоздаёт тип без `K0`. Если в журнале уже есть строки с `K0` — откат
**отказывает** с понятной ошибкой, а не теряет данные молча.

Revision ID: f1b2c3d4e5f6
Revises: f0a1b2c3d4e5
Create Date: 2026-12-12
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1b2c3d4e5f6"
down_revision: str | None = "f0a1b2c3d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Значения типа до этой ревизии (и после отката).
_CONTRACTS_WITHOUT_K0 = ("K1", "K2", "K3", "K4", "K5")

#: Все таблицы, чьи колонки используют тип `spine_contract`.
_USING_COLUMNS = (
    ("spine_call_log", "contract"),
    ("spine_outbox", "contract"),
    ("stage_progress", "contract"),
)

_K0_ROWS_SQL = sa.text(
    "SELECT (SELECT count(*) FROM spine_call_log WHERE contract::text = 'K0') "
    "+ (SELECT count(*) FROM spine_outbox WHERE contract::text = 'K0') "
    "+ (SELECT count(*) FROM stage_progress WHERE contract::text = 'K0')"
)


def upgrade() -> None:
    op.execute("ALTER TYPE spine_contract ADD VALUE IF NOT EXISTS 'K0'")
    logger.info("spine_contract: добавлено значение K0")


def downgrade() -> None:
    """Пересоздать тип без `K0`; при наличии строк с `K0` — отказать."""
    bind = op.get_bind()
    k0_rows = int(bind.execute(_K0_ROWS_SQL).scalar() or 0)
    if k0_rows:
        raise RuntimeError(
            "откат значения 'K0' из типа spine_contract невозможен: "
            f"строк с контрактом K0 в таблицах контура — {k0_rows}. "
            "Откат потерял бы данные журнала; оставьте ревизию накатанной"
        )
    op.execute("ALTER TYPE spine_contract RENAME TO spine_contract_old")
    op.execute(
        "CREATE TYPE spine_contract AS ENUM ("
        + ", ".join(f"'{value}'" for value in _CONTRACTS_WITHOUT_K0)
        + ")"
    )
    for table, column in _USING_COLUMNS:
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN {column} "
            "TYPE spine_contract USING "
            f"{column}::text::spine_contract"
        )
    op.execute("DROP TYPE spine_contract_old")
    logger.info("spine_contract: значение K0 удалено (тип пересоздан)")
