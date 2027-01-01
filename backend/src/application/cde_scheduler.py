"""APScheduler CDE-tracker: плановая синхронизация источников (задача 3.3).

Собирает адаптер источника по настройкам (`CDE_SOURCE`: vitrocad/streamcad,
fail-closed), запускает CronTrigger по `CDE_SYNC_CRON` (МСК) и для проектов
из `CDE_SYNC_PROJECT_IDS` выполняет синхронизацию с записью в `cde_sync_log`.
Ручной запуск — через `/api/cde/projects/{project_id}/sync`.
"""

from __future__ import annotations

import logging
from uuid import UUID

from backend.src.adapters.cde.streamcad_adapter import StreamCadAdapter
from backend.src.adapters.cde.vitrocad_adapter import VitroSharePointAdapter
from backend.src.domain.cde.source_port import SourceAdapter
from backend.src.domain.services.cde_sync_service import CdeSyncService

logger = logging.getLogger(__name__)


def build_cde_adapter(app_settings) -> SourceAdapter | None:
    """Адаптер активного источника по настройкам (fail-closed → None)."""
    if not getattr(app_settings, "CDE_ENABLED", False):
        return None
    source = (getattr(app_settings, "CDE_SOURCE", "") or "vitrocad").strip().lower()
    if source == "streamcad":
        if not getattr(app_settings, "cde_streamcad_ready", False):
            return None
        return StreamCadAdapter(
            base_url=app_settings.SOD_BASE_URL,
            token=app_settings.cde_streamcad_token,
        )
    if not getattr(app_settings, "vitrocad_ready", False):
        return None
    return VitroSharePointAdapter(
        base_url=app_settings.VITRO_BASE_URL,
        user=app_settings.VITRO_USER,
        password=app_settings.VITRO_PASSWORD,
        verify_ssl=app_settings.VITRO_VERIFY_SSL,
    )


async def run_sync_for_project(
    session,
    project_id: UUID,
    adapter: SourceAdapter,
    *,
    mode: str = "incremental",
) -> dict:
    """Синхронизировать один проект переданным адаптером (без commit)."""
    from backend.src.adapters.db.repositories.cde_repository import (
        SqlAlchemyCdeRepository,
    )

    repo = SqlAlchemyCdeRepository(session, project_id)
    return await CdeSyncService(repo, adapter).run(mode=mode)


class CdeSyncScheduler:
    """Планировщик APScheduler внутри backend (только при включённых флагах)."""

    def __init__(self, app_settings) -> None:
        self._settings = app_settings
        self._scheduler = None

    @property
    def running(self) -> bool:
        return self._scheduler is not None

    def start(self) -> None:
        if not (self._settings.CDE_ENABLED and self._settings.CDE_SYNC_ENABLED):
            return
        if build_cde_adapter(self._settings) is None:
            logger.warning(
                "CDE sync: источник '%s' не настроен — планировщик не запущен",
                self._settings.CDE_SOURCE,
            )
            return
        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler
            from apscheduler.triggers.cron import CronTrigger

            scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
            trigger = CronTrigger.from_crontab(
                self._settings.CDE_SYNC_CRON, timezone="Europe/Moscow"
            )
            scheduler.add_job(
                self._run_once,
                trigger,
                id="cde_sync_cron",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
            if getattr(self._settings, "CDE_SYNC_FULL_ON_START", False):
                # Догонка после перезапуска (замена ручному запуску прежнего
                # внешнего планировщика): один полный прогон сразу при старте.
                scheduler.add_job(
                    self._run_once,
                    "date",
                    kwargs={"mode": "full"},
                    id="cde_sync_start_full",
                    replace_existing=True,
                    max_instances=1,
                )
            scheduler.start()
            self._scheduler = scheduler
            logger.info(
                "CDE sync: APScheduler запущен (cron=%s, проектов=%s, full_on_start=%s)",
                self._settings.CDE_SYNC_CRON,
                len(self._settings.cde_sync_project_ids),
                bool(getattr(self._settings, "CDE_SYNC_FULL_ON_START", False)),
            )
        except Exception:  # noqa: BLE001
            logger.exception("CDE sync: не удалось запустить APScheduler")

    def shutdown(self) -> None:
        if self._scheduler is not None:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:  # noqa: BLE001
                logger.exception("CDE sync: ошибка остановки APScheduler")
            self._scheduler = None

    async def _run_once(self, mode: str = "incremental") -> None:
        """Один плановый прогон для проектов из CDE_SYNC_PROJECT_IDS.

        `mode="incremental"` — по расписанию; `mode="full"` — разовая догонка
        при старте (`CDE_SYNC_FULL_ON_START`).
        """
        project_ids = self._settings.cde_sync_project_ids
        if not project_ids:
            logger.warning(
                "CDE sync: CDE_SYNC_PROJECT_IDS не задан — прогон пропущен"
            )
            return
        adapter = build_cde_adapter(self._settings)
        if adapter is None:
            return
        from backend.src.adapters.db.session import AsyncSessionLocal

        for raw_id in project_ids:
            try:
                project_id = UUID(str(raw_id))
            except ValueError:
                logger.warning(
                    "CDE sync: некорректный UUID %r в CDE_SYNC_PROJECT_IDS", raw_id
                )
                continue
            try:
                async with AsyncSessionLocal() as session:
                    entry = await run_sync_for_project(
                        session, project_id, adapter, mode=mode
                    )
                    await session.commit()
                logger.info(
                    "CDE sync project=%s mode=%s status=%s created=%s updated=%s",
                    project_id,
                    mode,
                    entry.get("status"),
                    entry.get("created"),
                    entry.get("updated"),
                )
            except Exception:  # noqa: BLE001
                logger.exception(
                    "CDE sync project=%s mode=%s: ошибка прогона", project_id, mode
                )


def create_cde_scheduler(app_settings) -> CdeSyncScheduler:
    return CdeSyncScheduler(app_settings)
