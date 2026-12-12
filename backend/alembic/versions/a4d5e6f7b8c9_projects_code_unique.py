"""projects.code unique (адресация pull по коду проекта)

Аудит 15.12.2026, MAJOR-4: гвард изоляции и pull-маршруты адресуются
**кодом** проекта (`/api/spine/projects/{project_code}/…`), а уникальности
кода не было ни в БД, ни в `ProjectService.create_project`. При двух строках
с одним кодом `get_by_code` брал произвольную (`.first()`): доступ мог быть
разрешён по одному проекту, а `pull_sections(project_code)` уходил в СОД по
коду же, то есть адрес переставал называть периметр.

Замер перед правкой (dev `gip_assistant` на 127.0.0.1:5555):
`SELECT count(*) FROM projects` — 0 строк, дублей (`GROUP BY code HAVING
count(*)>1`) — 0, поэтому ограничение ставится без чистки данных. Если на
другом стенде дубли найдутся, `upgrade` упадёт — это и есть явный отказ:
дубли кодов надо развести руками, а не «выбрать первый».

Revision ID: a4d5e6f7b8c9
Revises: 03c835e43eef
Create Date: 2026-12-15 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a4d5e6f7b8c9'
down_revision: Union[str, None] = '03c835e43eef'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Явная проверка вместо тихого падения на UNIQUE: сообщение называет
    # число дублей и сами коды, иначе дефект данных пришлось бы искать по
    # `IntegrityError` из DDL.
    op.execute(
        """
        DO $$
        DECLARE
            dup_count integer;
            dup_list text;
        BEGIN
            SELECT count(*), string_agg(code || ' (' || n || ')', ', ')
              INTO dup_count, dup_list
              FROM (
                    SELECT code, count(*) AS n
                      FROM projects
                     GROUP BY code
                    HAVING count(*) > 1
                   ) d;
            IF dup_count > 0 THEN
                RAISE EXCEPTION
                    'projects.code не уникален: % дублирующихся код(ов): % — '
                    'разведите их до наката миграции a4d5e6f7b8c9',
                    dup_count, dup_list;
            END IF;
        END $$;
        """
    )
    op.create_unique_constraint('uq_projects_code', 'projects', ['code'])


def downgrade() -> None:
    op.drop_constraint('uq_projects_code', 'projects', type_='unique')
