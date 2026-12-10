"""roles and admin: users.role → VARCHAR(20), CHECK по 5 кодам, данные

Подзадача R1.1 пакета «модель ролей» (план `_analysis/plan_roles_v2.md`, §3).

upgrade:
1. `users.role` — тип `VARCHAR(10)` → `VARCHAR(20)` (коды `ORG_HEAD`/`GROUP_LEAD`
   в 10 символов не влезают);
2. данные: `DESIGNER` → `OBSERVER` (решение владельца D7 — роли «Проектировщик»
   в модели больше нет);
3. данные: `role='ADMIN'` всем пользователям с `is_admin = true` (решение D3 —
   роль вытесняет флаг; сам флаг не очищается, колонка остаётся deprecated);
4. счётчики перенесённых строк в лог + отказ, если после переноса остались
   значения вне пяти кодов (иначе CHECK упадёт на данных владельца с
   невнятной ошибкой PostgreSQL);
5. CHECK `ck_users_role_valid` по пяти кодам:
   `GIP`, `ORG_HEAD`, `GROUP_LEAD`, `ADMIN`, `OBSERVER`.

downgrade возвращает DDL (снимает CHECK, сужает тип до `VARCHAR(10)`), но
данные восстанавливает только частично, и это осознанное ограничение:

- `DESIGNER → OBSERVER` **необратимо**: после переноса строки неотличимы от
  исходных `OBSERVER`, «слепой» обратный перевод переписал бы невиновных.
  Перевод не выполняется.
- `ADMIN → is_admin = true` восстанавливается (флаг — старый носитель той же
  привилегии), после чего `ORG_HEAD`/`GROUP_LEAD`/`ADMIN` переводятся в `GIP`:
  в старом наборе ролей таких кодов нет, исходная роль теряется.
- серверного default у `users.role` нет (default задаётся моделью), поэтому
  `ALTER COLUMN ... SET DEFAULT` не выполняется: `DESIGNER` как дефолт вернётся
  только откатом кода модели на предыдущей ревизии.

Факт невосстановимых данных зафиксирован в `docs/context/TASKS.md` §5.

Revision ID: a7b8c9d0e1f2
Revises: e6a7b8c9d0e1
Create Date: 2026-12-10
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7b8c9d0e1f2"
down_revision: str | None = "e6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger(__name__)

_ROLE_CHECK = "role IN ('GIP', 'ORG_HEAD', 'GROUP_LEAD', 'ADMIN', 'OBSERVER')"


def _scalar(sql: str) -> int:
    """Выполнить `SELECT count(*)` и вернуть число (для отчёта и проверки)."""
    return op.get_bind().execute(sa.text(sql)).scalar_one()


def upgrade() -> None:
    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(10),
        type_=sa.String(20),
        existing_nullable=False,
    )

    # `op.execute()` в Alembic 1.20 + SQLAlchemy 2.0 возвращает None, у него нет
    # `.rowcount`: строки выполняем на bind напрямую, чтобы получить счётчики.
    bind = op.get_bind()
    to_observer = sa.text("UPDATE users SET role = 'OBSERVER' WHERE role = 'DESIGNER'")
    to_admin = sa.text("UPDATE users SET role = 'ADMIN' WHERE is_admin = true AND role <> 'ADMIN'")
    designer_rows = bind.execute(to_observer).rowcount or 0
    admin_rows = bind.execute(to_admin).rowcount or 0

    unknown = _scalar(f"SELECT count(*) FROM users WHERE NOT ({_ROLE_CHECK})")
    # WARNING, а не INFO: штатный `alembic` поднимает root-логгер до WARNING,
    # и INFO-счётчики при обычном прогоне не видны. print() запрещён правилом
    # проекта, поэтому числа выводим предупреждением.
    logger.warning(
        "M1 roles_and_admin: DESIGNER→OBSERVER — %d строк; "
        "is_admin→ADMIN — %d строк; строк вне пяти кодов ролей: %d",
        designer_rows,
        admin_rows,
        unknown,
    )
    if unknown:
        raise RuntimeError(
            f"users.role содержит {unknown} строк(и) вне набора "
            "{GIP, ORG_HEAD, GROUP_LEAD, ADMIN, OBSERVER}: CHECK не создан, "
            "данные требуют решения владельца"
        )

    op.create_check_constraint("ck_users_role_valid", "users", _ROLE_CHECK)


def downgrade() -> None:
    op.drop_constraint("ck_users_role_valid", "users", type_="check")

    # Флаг — старый носитель привилегии администратора: возвращаем его.
    op.execute("UPDATE users SET is_admin = true WHERE role = 'ADMIN'")
    # ORG_HEAD/GROUP_LEAD/ADMIN в старом наборе ролей отсутствуют:
    # исходная роль не восстанавливается, схлопываем в GIP (права не шире).
    op.execute("UPDATE users SET role = 'GIP' WHERE role IN ('ORG_HEAD', 'GROUP_LEAD', 'ADMIN')")

    # Нормализация перед сужением типа: значение длиннее 10 символов в
    # varchar(10) не влезет и уронило бы откат с ошибкой «value too long».
    # Штатно таких значений быть не может (CHECK допускает только коды ≤ 10),
    # но первая строка downgrade этот CHECK уже сняла, а полагаться на
    # блокировку ALTER (ACCESS EXCLUSIVE) как на единственную защиту от
    # вставки из другой сессии не будем: схлопываем в GIP заранее.
    op.execute("UPDATE users SET role = 'GIP' WHERE length(role) > 10")

    op.alter_column(
        "users",
        "role",
        existing_type=sa.String(20),
        type_=sa.String(10),
        existing_nullable=False,
    )
