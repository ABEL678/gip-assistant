"""rename document_versions.file_path to s3_key

Спека 8.0 §0.3 п.10 / §5 (M4): файлы живут в хранилище (S3/MinIO), в БД —
ключ объекта `s3_key`. Переименование колонки, а не пересоздание: данные
не теряются — прежнее значение пути становится ключом объекта.

Перенос самих файлов в бакет — отдельный скрипт
`backend/scripts/migrate_files_to_s3.py` (запускает владелец вручную).

Revision ID: c5a7e2f18d34
Revises: b3f7c1d94a20
Create Date: 2026-12-08 19:40:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c5a7e2f18d34'
down_revision: Union[str, None] = 'b3f7c1d94a20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        'document_versions',
        'file_path',
        new_column_name='s3_key',
        existing_type=sa.String(length=1000),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        'document_versions',
        's3_key',
        new_column_name='file_path',
        existing_type=sa.String(length=1000),
        existing_nullable=False,
    )
