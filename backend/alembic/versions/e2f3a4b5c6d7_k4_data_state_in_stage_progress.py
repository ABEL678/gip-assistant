"""k4 data_state and completeness in stage_progress

Пустой/частичный К4-конверт больше не выглядит как успешный факт: снимок
pull хранит явное состояние полноты (`data_state`) и то, что СОД сказал о
своих данных (`completeness`: причина, `not_implemented`, `approximation`,
`basis`). Обе колонки nullable — старые строки остаются валидными, ответы
без признаков неполноты пишут `NULL` (дефект «молча пустая панель»,
аудит 2026-12-15).

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-15 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e2f3a4b5c6d7'
down_revision: Union[str, None] = 'd1e2f3a4b5c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'stage_progress',
        sa.Column('data_state', sa.String(length=20), nullable=True),
    )
    op.add_column(
        'stage_progress',
        sa.Column(
            'completeness',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column('stage_progress', 'completeness')
    op.drop_column('stage_progress', 'data_state')
