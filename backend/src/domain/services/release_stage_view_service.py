"""Read-сервис обзора релиз-этапа (шаг 5.3).

Склейка последних снимков К3/К4 и протоколов К5 с элементами состава работ
**через реестр `ExternalIdLink`** (M:N: один комплект может покрывать
несколько элементов). Правило агрегации (план 5.3 §3.2):

- статус комплекта — из последнего по `received_at` снимка каждого комплекта;
  между комплектами — максимум `COALESCE(status_changed_at, received_at)`,
  при равенстве — «худший» по шкале (показываем риск, а не успокоение);
- исход и число замечаний — протокол с максимальным `presented_at`
  (при равенстве — `received_at`);
- внешний id без активной ссылки реестра или комплект без снимка К3 →
  запись в `diagnostics`, а не выдуманная связь;
- расчёта прогноза нет: дата приёмки — факт СОД (К4).
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from backend.src.domain.entities.backlog_item_rfi_link import BacklogItemRfiLink
from backend.src.domain.entities.decision import Decision
from backend.src.domain.entities.presentation_outcome import PresentationOutcome
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.ports.repositories import (
    BacklogItemRepository,
    BacklogItemRfiLinkRepository,
    DecisionRepository,
    ExternalIdLinkRepository,
    PresentationOutcomeRepository,
    ReleaseStageMilestoneRepository,
    ReleaseStageRepository,
    StageProgressRepository,
    TaskRepository,
)
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
    IncrementStatus,
    SpineContract,
)
from backend.src.domain.value_objects.release_stage_overview import (
    BacklogItemOverview,
    ReleaseStageOverview,
    RfiLinkView,
)

# Шкала «худший статус»: при равенстве времени показываем риск.
_STATUS_ORDER: dict[IncrementStatus, int] = {
    IncrementStatus.DRAFT: 0,
    IncrementStatus.READY: 1,
    IncrementStatus.PRESENTED: 2,
    IncrementStatus.ACCEPTED: 3,
    IncrementStatus.ACCEPTED_WITH_REMARKS: 4,
    IncrementStatus.REJECTED: 5,
}


def _max_moment(*values: datetime | None) -> datetime | None:
    present = [value for value in values if value is not None]
    return max(present) if present else None


class ReleaseStageViewService:
    """Сборка обзора этапа для ГИПа (только чтение)."""

    def __init__(
        self,
        *,
        stage_repo: ReleaseStageRepository,
        milestone_repo: ReleaseStageMilestoneRepository,
        backlog_repo: BacklogItemRepository,
        progress_repo: StageProgressRepository,
        outcome_repo: PresentationOutcomeRepository,
        decision_repo: DecisionRepository,
        rfi_link_repo: BacklogItemRfiLinkRepository,
        link_repo: ExternalIdLinkRepository,
        task_repo: TaskRepository,
    ) -> None:
        self._stage_repo = stage_repo
        self._milestone_repo = milestone_repo
        self._backlog_repo = backlog_repo
        self._progress_repo = progress_repo
        self._outcome_repo = outcome_repo
        self._decision_repo = decision_repo
        self._rfi_link_repo = rfi_link_repo
        self._link_repo = link_repo
        self._task_repo = task_repo

    async def build_overview(self, release_stage_id: UUID) -> ReleaseStageOverview:
        """Собрать агрегат страницы этапа.

        Raises:
            ValueError: этап не найден.
        """
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None:
            raise ValueError(f"релиз-этап не найден: {release_stage_id}")

        milestones = await self._milestone_repo.list_by_stage(release_stage_id)
        items = await self._backlog_repo.list_by_stage(release_stage_id)
        progress_rows = await self._progress_repo.list_by_stage(
            release_stage_id
        )
        latest = self._latest_snapshots(progress_rows)
        latest_k3 = {
            row.external_id: row
            for row in latest
            if row.contract == SpineContract.K3
        }
        k4_rows = [
            row for row in latest if row.contract == SpineContract.K4
        ]
        latest_k4 = (
            max(
                k4_rows,
                key=lambda row: _max_moment(
                    row.received_at, row.created_at
                )
                or datetime.min,
            )
            if k4_rows
            else None
        )

        outcomes = await self._outcome_repo.list_by_stage(release_stage_id)
        diagnostics: list[str] = []

        links = await self._link_repo.list_active_by_objects(
            ExternalIdObjectType.BACKLOG_ITEM, [item.id for item in items]
        )
        external_by_item: dict[UUID, str] = {
            link.object_id: link.external_id for link in links
        }
        item_by_external: dict[str, UUID] = {
            link.external_id: link.object_id for link in links
        }

        rfi_links = await self._rfi_link_repo.list_by_stage(release_stage_id)
        rfi_by_item: dict[UUID, list[BacklogItemRfiLink]] = {}
        for link in rfi_links:
            rfi_by_item.setdefault(link.backlog_item_id, []).append(link)

        today = date.today()
        item_views: list[BacklogItemOverview] = []
        for item in items:
            external_id = external_by_item.get(item.id)
            view = BacklogItemOverview(
                item=item, external_id=external_id
            )
            if external_id is not None:
                snapshot = self._best_k3_for(
                    external_id, latest_k3, diagnostics
                )
                if snapshot is not None:
                    view.increment_external_id = snapshot.external_id
                    view.increment_status = snapshot.increment_status
                outcome = self._latest_outcome_for(external_id, outcomes)
                if outcome is not None:
                    view.outcome = outcome.outcome
                    view.outcome_external_id = outcome.external_id
                    view.remarks_count = len(outcome.remarks or [])
                    if (
                        outcome.increment_external_id
                        and outcome.increment_external_id not in latest_k3
                    ):
                        diagnostics.append(
                            "комплект "
                            f"{outcome.increment_external_id}: снимок К3 "
                            "не принят — статус комплекта неизвестен"
                        )
            view.rfi_links = []
            for link in rfi_by_item.get(item.id, []):
                task = await self._task_repo.get_by_id(link.rfi_task_id)
                due = (
                    (task.rfi_due_date or task.deadline)
                    if task is not None
                    else None
                )
                is_overdue = bool(due is not None and due < today)
                view.rfi_links.append(
                    RfiLinkView(link=link, task=task, is_overdue=is_overdue)
                )
                if is_overdue:
                    view.overdue_rfi = True
            item_views.append(view)

        # Внешние id из фактов, которых нет среди элементов: диагностика.
        referenced: set[str] = set()
        for snapshot in latest_k3.values():
            referenced.update(snapshot.backlog_item_external_ids or [])
        for outcome in outcomes:
            referenced.update(outcome.backlog_item_external_ids or [])
        for external_id in sorted(referenced - set(item_by_external)):
            diagnostics.append(
                f"элемент не найден по external_id: {external_id}"
            )

        decisions = await self._decisions_for(outcomes)
        # К5: решение по протоколу — из реестра (`ExternalIdLink`), счётчик
        # задач — по actions всех версий протокола; новая версия строки
        # `remark_actions` не несёт, но панель не должна терять след.
        task_counts: dict[str, int] = {}
        for outcome in outcomes:
            tasks = sum(
                1
                for action in (outcome.remark_actions or [])
                if isinstance(action, dict) and action.get("kind") == "task"
            )
            if tasks:
                task_counts[outcome.external_id] = (
                    task_counts.get(outcome.external_id, 0) + tasks
                )

        decision_id_by_protocol: dict[str, UUID] = {}
        for outcome in outcomes:
            link = await self._link_repo.get_or_none(
                ExternalIdSource.SOD, outcome.external_id
            )
            if link is not None and link.object_type == ExternalIdObjectType.DECISION:
                decision_id_by_protocol[outcome.external_id] = link.object_id
        decision_by_protocol: dict[str, Decision] = {}
        if decision_id_by_protocol:
            loaded = {
                decision.id: decision
                for decision in await self._decision_repo.get_by_ids(
                    list(dict.fromkeys(decision_id_by_protocol.values()))
                )
            }
            decision_by_protocol = {
                protocol: loaded[decision_id]
                for protocol, decision_id in decision_id_by_protocol.items()
                if decision_id in loaded
            }

        return ReleaseStageOverview(
            stage=stage,
            milestones=milestones,
            items=item_views,
            progress=latest,
            latest_k4=latest_k4,
            outcomes=outcomes,
            decisions=decisions,
            presentation_decisions=decision_by_protocol,
            presentation_task_counts=task_counts,
            rfi_links=rfi_links,
            diagnostics=list(dict.fromkeys(diagnostics)),
        )

    # ---------- helpers ----------

    @staticmethod
    def _latest_snapshots(
        rows: list[StageProgress],
    ) -> list[StageProgress]:
        """Последний снимок на позицию (contract, external_id)."""
        latest: dict[tuple[SpineContract, str], StageProgress] = {}
        for row in rows:
            key = (row.contract, row.external_id)
            previous = latest.get(key)
            if previous is None or (
                _max_moment(row.received_at, row.created_at)
                or datetime.min
            ) >= (
                _max_moment(previous.received_at, previous.created_at)
                or datetime.min
            ):
                latest[key] = row
        return list(latest.values())

    @staticmethod
    def _best_k3_for(
        external_id: str,
        latest_k3: dict[str, StageProgress],
        diagnostics: list[str],
    ) -> StageProgress | None:
        """Комплект, дающий статус элементу: свежесть, затем «худший»."""
        candidates = [
            snapshot
            for snapshot in latest_k3.values()
            if external_id in (snapshot.backlog_item_external_ids or [])
        ]
        if not candidates:
            diagnostics.append(
                f"элемент {external_id}: снимок К3 не принят — "
                "статус комплекта неизвестен"
            )
            return None
        best = candidates[0]
        for candidate in candidates[1:]:
            best_moment = _max_moment(
                best.status_changed_at, best.received_at
            ) or datetime.min
            candidate_moment = _max_moment(
                candidate.status_changed_at, candidate.received_at
            ) or datetime.min
            if candidate_moment > best_moment:
                best = candidate
            elif candidate_moment == best_moment and (
                _STATUS_ORDER.get(candidate.increment_status or IncrementStatus.DRAFT, 0)
                > _STATUS_ORDER.get(best.increment_status or IncrementStatus.DRAFT, 0)
            ):
                best = candidate
        return best

    @staticmethod
    def _latest_outcome_for(
        external_id: str, outcomes: list[PresentationOutcome]
    ) -> PresentationOutcome | None:
        candidates = [
            outcome
            for outcome in outcomes
            if external_id in (outcome.backlog_item_external_ids or [])
        ]
        if not candidates:
            return None
        return max(
            candidates,
            key=lambda outcome: (
                outcome.presented_at or datetime.min,
                outcome.received_at or datetime.min,
            ),
        )

    async def _decisions_for(
        self, outcomes: list[PresentationOutcome]
    ):
        decision_ids: list[UUID] = []
        for outcome in outcomes:
            for action in outcome.remark_actions or []:
                if not isinstance(action, dict):
                    continue
                if action.get("kind") != "decision":
                    continue
                raw_id = action.get("object_id")
                if not raw_id:
                    continue
                try:
                    decision_ids.append(UUID(str(raw_id)))
                except ValueError:
                    continue
        if not decision_ids:
            return []
        return await self._decision_repo.get_by_ids(
            list(dict.fromkeys(decision_ids))
        )
