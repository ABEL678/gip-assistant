"""Сервис синхронизации CDE-tracker: источник → БД ГИП-Ассистента + sync_log.

Единая точка записи среза (листы, замечания, комплекты) через адаптеры
`SourceAdapter` (Витрокад legacy / СОД целевой). Каждая синхронизация
создаёт запись в журнале `cde_sync_log` (создано, обновлено, ошибки,
источник, режим, длительность, предупреждение о незащищённом TLS).
Данные в БД при ошибке источника не меняются.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from backend.src.domain.cde.entities import CdeCommentRow, CdeKitRow, CdeSheetRow
from backend.src.domain.cde.ports import CdeRepository
from backend.src.domain.cde.source_port import SourceAdapter


class CdeSyncService:
    """Синхронизация данных CDE-tracker (порт `sync_runner` из vitro-tracker)."""

    def __init__(self, repo: CdeRepository, adapter: SourceAdapter) -> None:
        self._repo = repo
        self._adapter = adapter

    async def run(self, *, mode: str = "incremental") -> dict[str, Any]:
        """Выполнить синхронизацию и записать итог в журнал.

        mode: "incremental" (по умолчанию) | "full".
        Возвращает запись журнала (dict). При ошибке источника журнал
        получает статус ERROR/errors=1, БД не изменяется.
        """
        started = datetime.now(UTC)
        source = getattr(self._adapter, "source", "") or "unknown"
        try:
            snapshot = (
                await self._adapter.fetch_snapshot()
                if mode == "full"
                else await self._adapter.fetch_changes()
            )
        except Exception as exc:  # noqa: BLE001
            message = f"{type(exc).__name__}: {exc}"
            entry = {
                "started_at": started,
                "finished_at": datetime.now(UTC),
                "source": source,
                "mode": mode,
                "status": "ERROR",
                "created": 0,
                "updated": 0,
                "errors": 1,
                "changed": False,
                "insecure_tls": bool(getattr(self._adapter, "insecure_tls", False)),
                "message": message,
            }
            await self._repo.log_sync(entry)
            return entry

        sheet_rows = [CdeSheetRow.from_mapping(r) for r in snapshot.sheets]
        comment_rows = [CdeCommentRow.from_mapping(r) for r in snapshot.comments]
        kit_rows = [CdeKitRow.from_mapping(r) for r in snapshot.kits]

        sc, su = await self._repo.save_sheets(sheet_rows) if sheet_rows else (0, 0)
        cc, cu = await self._repo.save_comments(comment_rows) if comment_rows else (0, 0)
        kc, ku = await self._repo.save_kits(kit_rows) if kit_rows else (0, 0)

        created = sc + cc + kc
        updated = su + cu + ku
        changed = bool(created or updated)
        entry = {
            "started_at": started,
            "finished_at": datetime.now(UTC),
            "source": snapshot.source or source,
            "mode": mode,
            "status": "OK",
            "created": created,
            "updated": updated,
            "errors": 0,
            "changed": changed,
            "insecure_tls": bool(snapshot.insecure_tls),
            "message": (
                "изменений нет"
                if not changed
                else f"создано {created}, обновлено {updated}"
            ),
        }
        await self._repo.log_sync(entry)
        return entry
