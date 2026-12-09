"""Сервис SLA-зависимостей «элемент состава работ ↔ RFI» (шаг 5.3).

Привязка выполняется действием ГИПа (роут `POST /api/backlog-items/{id}/
rfi-links`); автоматическое сопоставление RFI ↔ элемент (по external_id или
формулировке) — вне шага (правила маппинга — отдельное решение).
"""

from __future__ import annotations

from uuid import UUID

from backend.src.domain.entities.backlog_item_rfi_link import (
    SLA_TYPES,
    BacklogItemRfiLink,
)
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    BacklogItemRfiLinkRepository,
    StageProgressRepository,
    TaskRepository,
)


class BacklogItemRfiLinkService:
    """Создание и чтение SLA-зависимостей RFI ↔ элемент состава."""

    def __init__(
        self,
        *,
        link_repo: BacklogItemRfiLinkRepository,
        backlog_repo: BacklogItemRepository,
        task_repo: TaskRepository,
        progress_repo: StageProgressRepository | None = None,
    ) -> None:
        self._link_repo = link_repo
        self._backlog_repo = backlog_repo
        self._task_repo = task_repo
        self._progress_repo = progress_repo

    async def create(
        self,
        backlog_item_id: UUID,
        rfi_task_id: UUID,
        *,
        sla_type: str = "response",
        affects_forecast: bool = True,
        impact_days: int | None = None,
    ) -> BacklogItemRfiLink:
        """Привязать RFI к элементу; повтор пары идемпотентен.

        Raises:
            ValueError: элемент/RFI не найдены, задача не RFI, разные проекты,
                недопустимый `sla_type` или `impact_days` вне 0…365.
        """
        item = await self._backlog_repo.get(backlog_item_id)
        if item is None:
            raise ValueError(f"элемент состава работ не найден: {backlog_item_id}")
        task = await self._task_repo.get_by_id(rfi_task_id)
        if task is None:
            raise ValueError(f"задача не найдена: {rfi_task_id}")
        if not task.is_rfi:
            raise ValueError(
                "привязать можно только RFI-задачу (is_rfi=true)"
            )
        if task.project_id != item.project_id:
            raise ValueError(
                "RFI и элемент состава относятся к разным проектам"
            )
        if sla_type not in SLA_TYPES:
            raise ValueError(
                f"недопустимый тип SLA: {sla_type!r} "
                f"(допустимо: {', '.join(SLA_TYPES)})"
            )
        if impact_days is not None and not 0 <= impact_days <= 365:
            raise ValueError("impact_days должен быть в диапазоне 0…365")

        existing = await self._link_repo.get_by_pair(
            backlog_item_id, rfi_task_id
        )
        if existing is not None:
            return existing

        return await self._link_repo.save(
            BacklogItemRfiLink(
                backlog_item_id=backlog_item_id,
                rfi_task_id=rfi_task_id,
                sla_type=sla_type,
                affects_forecast=affects_forecast,
                impact_days=impact_days,
            )
        )

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[BacklogItemRfiLink]:
        """SLA-зависимости этапа."""
        return await self._link_repo.list_by_stage(release_stage_id)
