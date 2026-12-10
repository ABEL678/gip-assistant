"""project_sections.code → VARCHAR(50): согласование длины с кодами фактов

Приёмочный аудит пакета, находка P-3. `project_sections.code` был
`VARCHAR(20)`, а коды фактов — `tasks.section_code`/`to_section_code`,
`cross_tasks.from_section_code`/`to_section_code`, `documents.section_code` —
`VARCHAR(50)` и принимаются API с `max_length=50` (`application/dto/*.py`).
Сид `d0e1f2a3b4c5` и CLI `scripts/seed_project_sections.py` **копируют коды
фактов в справочник**, поэтому проект, у которого в факте записан код длиннее
20 символов, ронял бы сид/CLI ошибкой `StringDataRightTruncation` (500), а после
составных FK ревизии R1.6 такой код стал бы физически непредставим в
`project_sections` — то есть FK нельзя было бы накатить на живых данных.

**Выбор: расширять справочник, а не сужать факты.** Обоснование:

1. факты уже хранят коды до 50 символов и API их принимает — сужение до 20
   потребовало бы миграции существующих данных владельца (`length(code) > 20`)
   и нового ограничения на всех путях записи фактов (`documents`, `tasks`,
   `cross_tasks`) вместо одного `ALTER TYPE` здесь;
2. `VARCHAR(20)` не нёс семантики ограничения: пресеты ПП № 87 (максимум
   `ЭОМ`/`СПА`, 3 символа) в него влезают с запасом, а расхождение с фактами
   было именно рассинхронизацией, а не правилом домена;
3. стыковка со СОД/спайном идёт **по значению** кода, а не по длине колонки,
   поэтому «как `Section.code` в СОД» не аргумент в пользу 20;
4. путь назад остаётся явным: `downgrade` возвращает 20 и **отказывает** с
   понятной ошибкой, если в данных есть код длиннее 20 — молчаливое усечение
   потеряло бы данные.

На момент наката (10.12.2026) кодов длиннее 20 в БД нет: 476 разделов на 25
проектов, максимум — 3 символа (`ООС`/`ПОС`/`ПОД`/`ЭОМ`), то есть `ALTER TYPE`
без переписывания данных.

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-10
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1f2a3b4c5d6"
down_revision: str | None = "d0e1f2a3b4c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: Длина кода фактов (проверено по моделям `tasks`, `cross_tasks`, `documents`
#: и DTO: `max_length=50`). Справочник приводится к ней, а не наоборот.
_CODE_LENGTH = 50
_OLD_CODE_LENGTH = 20

_LONGEST_CODE_SQL = sa.text(
    "SELECT count(*) FROM project_sections WHERE length(code) > :limit"
)


def upgrade() -> None:
    bind = op.get_bind()
    longest = bind.execute(
        sa.text("SELECT coalesce(max(length(code)), 0) FROM project_sections")
    ).scalar()
    op.alter_column(
        "project_sections",
        "code",
        existing_type=sa.String(_OLD_CODE_LENGTH),
        type_=sa.String(_CODE_LENGTH),
        existing_nullable=False,
    )
    logger.info(
        "project_sections.code: VARCHAR(%d) → VARCHAR(%d); "
        "максимальная длина кода в данных — %s",
        _OLD_CODE_LENGTH,
        _CODE_LENGTH,
        longest,
    )


def downgrade() -> None:
    """Вернуть 20, если это безопасно; иначе отказать (данные не усекаем)."""
    bind = op.get_bind()
    too_long = int(
        bind.execute(_LONGEST_CODE_SQL, {"limit": _OLD_CODE_LENGTH}).scalar() or 0
    )
    if too_long:
        raise RuntimeError(
            "откат project_sections.code до VARCHAR(20) невозможен: "
            f"разделов с кодом длиннее {_OLD_CODE_LENGTH} символов — {too_long}. "
            "Сократите коды разделов (П-4: переименование используемого кода "
            "запрещено) или оставьте ревизию накатанной"
        )
    op.alter_column(
        "project_sections",
        "code",
        existing_type=sa.String(_CODE_LENGTH),
        type_=sa.String(_OLD_CODE_LENGTH),
        existing_nullable=False,
    )
    logger.info(
        "project_sections.code: VARCHAR(%d) → VARCHAR(%d)",
        _CODE_LENGTH,
        _OLD_CODE_LENGTH,
    )
