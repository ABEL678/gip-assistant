"""Alembic env.py — async-версия для SQLAlchemy 2.0 + asyncpg."""

import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Добавляем корень проекта в sys.path
sys.path.append(str(Path(__file__).resolve().parents[2]))

from backend.src.adapters.db.base import Base  # noqa: E402
from backend.src.adapters.db.models import *  # noqa: F401,F403,E402
from backend.src.config import settings  # noqa: E402

# Alembic Config object
config = context.config

# Устанавливаем URL из настроек (async URL)
config.set_main_option("sqlalchemy.url", settings.database_url)

# Логирование
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Метаданные для autogenerate
target_metadata = Base.metadata

#: Префикс служебных таблиц Alembic (журнал data-миграций
#: `alembic_seed_sections`, ревизия `d0e1f2a3b4c5`). Такие таблицы ведёт сам
#: Alembic, а не модели приложения, поэтому в сравнение с `Base.metadata` они
#: не входят: иначе `alembic check` всегда сообщал бы о «лишней» таблице.
_ALEMBIC_INTERNAL_PREFIX = "alembic_"


def include_object(object_, name, type_, reflected, compare_to) -> bool:  # noqa: ANN001
    """Исключить служебные таблицы Alembic из autogenerate."""
    if type_ == "table" and name and name.startswith(_ALEMBIC_INTERNAL_PREFIX):
        return False
    return True


def run_migrations_offline() -> None:
    """Запуск миграций в offline-режиме (без подключения)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Async-миграции."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Онлайн-режим."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()