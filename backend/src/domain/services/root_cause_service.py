"""RootCauseService — дерево причин сбоя (пакет 2 плана методик, DOMAIN §6.1).

«5 почему» и диаграмма Исикавы — **две визуализации одного дерева**: сервис
даёт структуру, глубину и категории, формулировки причин — ГИП (DOMAIN §2:
«система предлагает — ГИП утверждает»). ИИ-предложение причин — отдельный шаг,
не пакет 2.

Дерево привязано к факту-источнику (`CauseSourceType`): замечание протокола
предъявления, отклонённое предъявление, стоп-сигнал, просроченная задача.
Факт проверяется на существование и принадлежность проекту **до записи**:

* `remark` / `presentation_rejected` — `PresentationOutcome` → релиз-этап →
  проект; для замечания ключ `source_key` обязан быть среди `remarks`
  протокола, для `presentation_rejected` исход протокола — `rejected`;
* `stop_flag` — `StopFlag` → ревизия → документ → проект;
* `overdue_task` — `Task` проекта с прошедшим сроком и не закрытая.

Сервис не знает о HTTP: `RootCauseNotFoundError` и `RootCauseInvariantError` —
для границы API (404 / 422).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from backend.src.domain.entities.root_cause import (
    RootCauseInvariantError,
    RootCauseNode,
    ensure_source_key_allowed,
    normalize_root_cause_category,
    normalize_root_cause_text,
    normalize_source_key,
    validate_parent_link,
    validate_root_cause_promotion,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.ports.repositories import (
    DocumentRepository,
    PresentationOutcomeRepository,
    ReleaseStageRepository,
    RevisionRepository,
    RootCauseRepository,
    StopFlagRepository,
    TaskRepository,
)
from backend.src.domain.value_objects.enums import (
    CauseSourceType,
    PresentationOutcomeStatus,
    TaskStatus,
)


class RootCauseNotFoundError(LookupError):
    """Узел дерева причин не найден (ответ API — 404)."""


@dataclass(frozen=True)
class RootCauseTree:
    """Дерево причин одного факта: узлы и ключ факта."""

    project_id: UUID
    source_type: CauseSourceType
    source_id: UUID
    source_key: str | None
    nodes: list[RootCauseNode]


class RootCauseService:
    """Дерево причин сбоя: чтение, добавление узла, пометка корневой причины."""

    def __init__(
        self,
        root_cause_repo: RootCauseRepository,
        presentation_outcome_repo: PresentationOutcomeRepository,
        release_stage_repo: ReleaseStageRepository,
        stop_flag_repo: StopFlagRepository,
        revision_repo: RevisionRepository,
        document_repo: DocumentRepository,
        task_repo: TaskRepository,
    ) -> None:
        self._root_cause_repo = root_cause_repo
        self._outcome_repo = presentation_outcome_repo
        self._stage_repo = release_stage_repo
        self._stop_flag_repo = stop_flag_repo
        self._revision_repo = revision_repo
        self._document_repo = document_repo
        self._task_repo = task_repo

    # ---------- Чтение ----------

    async def list_tree(
        self,
        project_id: UUID,
        source_type: CauseSourceType,
        source_id: UUID,
        source_key: str | None = None,
    ) -> RootCauseTree:
        """Узлы дерева одного факта-источника (без записи)."""
        key = normalize_source_key(source_key)
        nodes = await self._root_cause_repo.list_by_source(
            project_id, source_type, source_id, key
        )
        return RootCauseTree(
            project_id=project_id,
            source_type=source_type,
            source_id=source_id,
            source_key=key,
            nodes=nodes,
        )

    # ---------- Запись ----------

    async def add_node(
        self,
        project_id: UUID,
        source_type: CauseSourceType,
        source_id: UUID,
        text: str,
        *,
        source_key: str | None = None,
        parent_id: UUID | None = None,
        category: str | None = None,
        created_by: UUID | None = None,
    ) -> RootCauseNode:
        """Добавить причину в дерево факта (формулировку даёт ГИП).

        Raises:
            RootCauseInvariantError: пустая/длинная формулировка, неизвестный
                факт-источник или чужой проект, родитель из другого дерева,
                предел глубины, ребёнок у корневой причины, ключ замечания
                у источника, отличного от `remark`.
        """
        text_value = normalize_root_cause_text(text)
        key = normalize_source_key(source_key)
        category_value = normalize_root_cause_category(category)
        await self._ensure_source(project_id, source_type, source_id, key)

        parent: RootCauseNode | None = None
        if parent_id is not None:
            parent = await self._root_cause_repo.get_by_id(parent_id)
        node = RootCauseNode(
            project_id=project_id,
            source_type=source_type,
            source_id=source_id,
            text=text_value,
            source_key=key,
            parent_id=parent_id,
            category=category_value,
            created_by=created_by,
        )
        node.depth = validate_parent_link(node, parent)
        return await self._root_cause_repo.save(node)

    async def mark_root_cause(self, node_id: UUID) -> RootCauseTree:
        """Пометить узел корневой причиной дерева.

        Корневая причина — только лист; на дерево ровно одна: прежняя
        пометка снимается в той же операции.

        Raises:
            RootCauseNotFoundError: узла нет.
            RootCauseInvariantError: у узла есть дочерние причины.
        """
        node = await self._root_cause_repo.get_by_id(node_id)
        if node is None:
            raise RootCauseNotFoundError(f"узел дерева причин не найден: {node_id}")
        nodes = await self._root_cause_repo.list_by_source(
            node.project_id, node.source_type, node.source_id, node.source_key
        )
        previous = validate_root_cause_promotion(nodes, node)
        for item in previous:
            item.is_root_cause = False
            await self._root_cause_repo.save(item)
        node.is_root_cause = True
        await self._root_cause_repo.save(node)
        nodes = await self._root_cause_repo.list_by_source(
            node.project_id, node.source_type, node.source_id, node.source_key
        )
        return RootCauseTree(
            project_id=node.project_id,
            source_type=node.source_type,
            source_id=node.source_id,
            source_key=node.source_key,
            nodes=nodes,
        )

    # ---------- Проверка факта-источника ----------

    async def _ensure_source(
        self,
        project_id: UUID,
        source_type: CauseSourceType,
        source_id: UUID,
        source_key: str | None,
    ) -> None:
        """Факт-источник существует и принадлежит проекту."""
        ensure_source_key_allowed(source_type, source_key)
        if source_type in (
            CauseSourceType.REMARK,
            CauseSourceType.PRESENTATION_REJECTED,
        ):
            await self._ensure_presentation_source(
                project_id, source_type, source_id, source_key
            )
        elif source_type == CauseSourceType.STOP_FLAG:
            await self._ensure_stop_flag_source(project_id, source_id)
        else:
            await self._ensure_overdue_task_source(project_id, source_id)

    async def _ensure_presentation_source(
        self,
        project_id: UUID,
        source_type: CauseSourceType,
        outcome_id: UUID,
        source_key: str | None,
    ) -> None:
        outcome = await self._outcome_repo.get_by_id(outcome_id)
        if outcome is None:
            raise RootCauseInvariantError(
                f"протокол предъявления не найден: {outcome_id}"
            )
        await self._ensure_stage_project(outcome.release_stage_id, project_id)
        if source_type == CauseSourceType.PRESENTATION_REJECTED:
            if outcome.outcome != PresentationOutcomeStatus.REJECTED:
                raise RootCauseInvariantError(
                    "протокол не отклонён: источник presentation_rejected "
                    f"требует исхода rejected (сейчас {outcome.outcome.value})"
                )
            return
        if source_key is None:
            raise RootCauseInvariantError(
                "для источника remark нужен source_key — external_id замечания "
                "в протоколе"
            )
        remark_ids = {
            str(remark.get("external_id"))
            for remark in outcome.remarks or []
            if isinstance(remark, dict) and remark.get("external_id")
        }
        if source_key not in remark_ids:
            raise RootCauseInvariantError(
                f"замечание {source_key!r} не найдено в протоколе {outcome.id}"
            )

    async def _ensure_stage_project(
        self, stage_id: UUID, project_id: UUID
    ) -> None:
        stage = await self._stage_repo.get(stage_id)
        if stage is None or stage.project_id != project_id:
            raise RootCauseInvariantError(
                "факт-источник относится к другому проекту"
            )

    async def _ensure_stop_flag_source(
        self, project_id: UUID, stop_flag_id: UUID
    ) -> None:
        flag = await self._stop_flag_repo.get_by_id(stop_flag_id)
        if flag is None:
            raise RootCauseInvariantError(f"стоп-сигнал не найден: {stop_flag_id}")
        revision = await self._revision_repo.get_by_id(flag.revision_id)
        if revision is None:
            raise RootCauseInvariantError(
                f"ревизия стоп-сигнала не найдена: {flag.revision_id}"
            )
        document = await self._document_repo.get_by_id(revision.document_id)
        if document is None or document.project_id != project_id:
            raise RootCauseInvariantError(
                "стоп-сигнал относится к другому проекту"
            )

    async def _ensure_overdue_task_source(
        self, project_id: UUID, task_id: UUID
    ) -> None:
        task = await self._task_repo.get_by_id(task_id)
        if task is None:
            raise RootCauseInvariantError(f"задача не найдена: {task_id}")
        if task.project_id != project_id:
            raise RootCauseInvariantError("задача относится к другому проекту")
        violation = overdue_violation(task, today=date.today())
        if violation is not None:
            raise RootCauseInvariantError(violation)


#: Закрытые статусы задачи — просрочкой не считаются.
_TERMINAL_TASK_STATUSES = frozenset({TaskStatus.DONE, TaskStatus.CANCELLED})


def overdue_violation(task: Task, *, today: date) -> str | None:
    """Почему задача не является фактом «просрочена» (`None` — просрочена).

    Правило без домыслов: срок задан, срок в прошлом, задача не закрыта.
    """
    if task.status in _TERMINAL_TASK_STATUSES:
        return "задача закрыта: просрочка не подтверждается"
    if task.deadline is None:
        return "у задачи нет срока: просрочка не подтверждается"
    if task.deadline >= today:
        return f"срок задачи не истёк: {task.deadline.isoformat()}"
    return None
