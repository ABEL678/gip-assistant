"""PremiseService — бизнес-логика вводных."""

import logging
from uuid import UUID

from backend.src.domain.entities.premise import Premise
from backend.src.domain.ports.repositories import GoalRepository, PremiseRepository
from backend.src.domain.services.verdict_staleness import (
    changed_data_fields,
    evidence_fields,
    evidence_fields_for_goal,
    verdict_after_evidence_change,
)
from backend.src.domain.value_objects.enums import PremiseCategory

logger = logging.getLogger(__name__)


class PremiseService:
    """Сервис работы с вводными (Premise).

    Если передан `goal_repo`, изменение вводной синхронизирует вердикты
    зависимых целей: доказательство изменили — вердикт не остаётся
    «подтверждено» молча (DOMAIN.md §4.4.1, «изменено молча ≠ принято»).
    Без `goal_repo` сервис работает как раньше (только вводные).
    """

    def __init__(
        self,
        repo: PremiseRepository,
        goal_repo: GoalRepository | None = None,
    ) -> None:
        self._repo = repo
        self._goal_repo = goal_repo

    async def get(self, premise_id: UUID) -> Premise | None:
        """Найти вводную по ID."""
        return await self._repo.get_by_id(premise_id)

    async def list_by_project(self, project_id: UUID) -> list[Premise]:
        """Список вводных проекта."""
        return await self._repo.list_by_project(project_id)

    async def create(
        self,
        project_id: UUID,
        category: PremiseCategory,
        name: str,
        source_document_id: UUID | None = None,
        **kwargs,
    ) -> Premise:
        """Создать вводную.

        Args:
            project_id: UUID проекта.
            category: Категория вводной.
            name: Название (не пустое).

        Kwargs:
            source, date, actual, mandatory, link, valid_until, data, schema.

        Raises:
            ValueError: если name пустое после strip.
        """
        name = name.strip()
        if not name:
            raise ValueError("Название вводной не может быть пустым")

        premise = Premise(
            project_id=project_id,
            category=category,
            name=name,
            source_document_id=source_document_id,
            **kwargs,
        )
        return await self._repo.save(premise)

    async def update(
        self,
        premise_id: UUID,
        **kwargs,
    ) -> Premise:
        """Обновить вводную.

        Args:
            premise_id: UUID вводной.

        Raises:
            ValueError: если вводная не найдена.
        """
        premise = await self._repo.get_by_id(premise_id)
        if premise is None:
            raise ValueError(f"Вводная {premise_id} не найдена")

        old_data = dict(premise.data)
        for key, value in kwargs.items():
            if value is not None and hasattr(premise, key):
                setattr(premise, key, value)

        saved = await self._repo.save(premise)
        await self._sync_dependent_goals(
            saved,
            changed_data_fields(old_data, saved.data),
            previous_data=old_data,
        )
        return saved

    async def delete(self, premise_id: UUID) -> None:
        """Удалить вводную.

        Raises:
            ValueError: если вводная не найдена.
        """
        premise = await self._repo.get_by_id(premise_id)
        if premise is None:
            raise ValueError(f"Вводная {premise_id} не найдена")

        # Удаление вводной уносит доказательство целиком.
        await self._sync_dependent_goals(premise, set(premise.data))
        await self._repo.delete(premise_id)

    async def _sync_dependent_goals(
        self,
        premise: Premise,
        changed_fields: set[str],
        previous_data: dict[str, object] | None = None,
    ) -> None:
        """Пересмотреть вердикты целей, опиравшихся на изменённую вводную.

        Правило — `verdict_staleness.verdict_after_evidence_change`
        (DOMAIN.md §4.4.1). Без `goal_repo` шаг пропускается.

        Доказательства считаются по снимкам «до» и «после»: снятие
        владельца у поля тоже меняет основание вердикта.
        """
        if self._goal_repo is None or not changed_fields:
            return

        goals = await self._goal_repo.list_by_project(premise.project_id)
        for goal in goals:
            if premise.id not in goal.premise_ids:
                continue
            evidence = evidence_fields_for_goal(goal, premise)
            if previous_data:
                evidence |= evidence_fields(goal, previous_data)
            new_status = verdict_after_evidence_change(
                goal.verification_status,
                changed_fields,
                evidence,
            )
            if new_status is None or new_status == goal.verification_status:
                continue
            previous = goal.verification_status
            goal.verification_status = new_status
            await self._goal_repo.save(goal)
            logger.info(
                "Вердикт цели %s изменён после правки вводной %s: %s -> %s",
                goal.id,
                premise.id,
                previous,
                new_status,
            )
