"""Разовый перенос локальных файлов версий документов в S3 (M4).

Что делает:
1. Читает строки `document_versions`, у которых `s3_key` — это ещё прежний
   локальный путь (файл существует на диске).
2. Заливает байты в бакет (`StoragePort`, текущий `STORAGE_BACKEND=s3`).
3. Обновляет `s3_key` на ключ объекта в хранилище.

Идемпотентность: после переноса `s3_key` перестаёт указывать на локальный
файл, поэтому повторный запуск такие строки пропускает.

Запуск — ТОЛЬКО вручную владельцем (не вызывается ни из Alembic, ни из
app-старта):

    # из корня репозитория, при STORAGE_BACKEND=s3 в .env
    .venv\\Scripts\\python.exe -m backend.scripts.migrate_files_to_s3 --dry-run
    .venv\\Scripts\\python.exe -m backend.scripts.migrate_files_to_s3

Ключи доступа к S3 берутся только из settings/.env (S3_ACCESS_KEY,
S3_SECRET_KEY) и не логируются.
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from sqlalchemy import select

from backend.src.adapters.db.models.document_version import DocumentVersionModel
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.storage import STORAGE_BACKEND_S3, build_storage
from backend.src.config import settings
from backend.src.domain.ports.storage_port import StorageError
from backend.src.domain.services.document_version_service import (
    build_document_object_key,
)

logger = logging.getLogger("migrate_files_to_s3")


async def migrate(dry_run: bool) -> int:
    """Перенести файлы. Возвращает код выхода (0 — успех)."""
    if settings.STORAGE_BACKEND.strip().lower() != STORAGE_BACKEND_S3:
        logger.error(
            "STORAGE_BACKEND=%r: перенос имеет смысл только при 's3'",
            settings.STORAGE_BACKEND,
        )
        return 2

    storage = build_storage(settings)
    migrated = 0
    skipped = 0
    failed = 0

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(DocumentVersionModel))
        rows = list(result.scalars().all())

        for model in rows:
            legacy_path = Path(model.s3_key)
            if not legacy_path.is_file():
                # Уже перенесено (или файла нет) — не трогаем.
                skipped += 1
                continue

            new_key = build_document_object_key(model.document_id, model.version)

            if dry_run:
                logger.info(
                    "dry_run version_id=%s legacy=%s -> key=%s",
                    model.id,
                    model.s3_key,
                    new_key,
                )
                migrated += 1
                continue

            try:
                data = legacy_path.read_bytes()
                await storage.save(new_key, data, None)
            except (OSError, StorageError) as err:
                logger.error(
                    "failed version_id=%s key=%s: %s", model.id, model.s3_key, err
                )
                failed += 1
                continue

            model.s3_key = new_key
            migrated += 1
            logger.info("migrated version_id=%s -> %s", model.id, new_key)

        if not dry_run:
            # Единственное место проекта, где commit вызывается вручную:
            # скрипт работает вне запросного цикла (как Telegram-фоновые
            # обработчики, см. отчёт аудита m6).
            await session.commit()

    logger.info(
        "done dry_run=%s migrated=%s skipped=%s failed=%s",
        dry_run,
        migrated,
        skipped,
        failed,
    )
    return 0 if failed == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Перенос локальных файлов версий документов в S3 (M4).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="только показать план переноса, ничего не менять",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    return asyncio.run(migrate(dry_run=args.dry_run))


if __name__ == "__main__":
    sys.exit(main())
