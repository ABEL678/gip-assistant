"""PremiseService — бизнес-логика вводных."""

import logging
from typing import Any
from uuid import UUID

from backend.src.domain.entities.agent_log import AgentLogEntry
from backend.src.domain.entities.premise import Premise
from backend.src.domain.ports.repositories import (
    AgentLogRepository,
    GoalRepository,
    PremiseRepository,
)
from backend.src.domain.services.verdict_staleness import (
    changed_data_fields,
    evidence_fields,
    evidence_fields_for_goal,
    verdict_after_acknowledgement,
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

    Если передан `agent_log_repo`, каждое ознакомление с изменением оставляет
    след в журнале действий (`AgentLog`, RULES.md §12.5.5, DOMAIN.md §9.2):
    кто (`actor_user_id`) и когда (`created_at`) закрыл сигнал — по одному
    флагу `notified: bool` это восстановить нельзя.
    """

    #: Метка действия в журнале: ознакомление с изменением доказательства.
    ACTION_ACKNOWLEDGE = "premise_acknowledge"
    AGENT_NAME = "premise_service"

    def __init__(
        self,
        repo: PremiseRepository,
        goal_repo: GoalRepository | None = None,
        agent_log_repo: AgentLogRepository | None = None,
    ) -> None:
        self._repo = repo
        self._goal_repo = goal_repo
        self._agent_log_repo = agent_log_repo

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

        Если правка затронула доказательство (`data`), признак `notified`
        сбрасывается: изменение внесено, но исполнителю о нём не сообщали
        (DOMAIN.md §4.4.1, «изменено молча ≠ принято»). Возвращает признак в
        True только ознакомление — `acknowledge_change`.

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

        changed_fields = changed_data_fields(old_data, premise.data)
        if changed_fields:
            premise.notified = False

        saved = await self._repo.save(premise)
        await self._sync_dependent_goals(
            saved,
            changed_fields,
            previous_data=old_data,
        )
        return saved

    async def acknowledge_change(
        self,
        premise_id: UUID,
        actor_user_id: UUID | None = None,
    ) -> Premise:
        """Отметить изменение вводной как доведённое до исполнителя (ознакомление).

        Ставит `notified=True` и снимает сигнал «изменено молча» с вердиктов
        зависимых целей: изменение перестаёт быть молчаливым и становится
        «требует проверки» (`REQUIRES_CHECK`) — `verdict_after_acknowledgement`.
        Сигнал снимается только когда ознакомление **покрывает все** вводные
        цели: если у цели есть другая вводная с `notified=False`, вердикт
        остаётся `changed_silently` (частичное ознакомление не гасит сигнал).

        Идемпотентно, но **не** «игнорирующе»: повторный вызов по уже
        ознакомленной вводной не меняет флаг, однако синхронизация целей
        выполняется **всегда**. Иначе состояние «`notified=true`, а цель всё
        ещё `changed_silently`» (исторические строки после миграции с
        `DEFAULT true`; цель, созданная сразу в `changed_silently`) новым
        входом не закрывалось бы никогда. Правило идемпотентно само: для
        целей не в `changed_silently` оно возвращает `None`.

        След действия пишется в журнал (`AgentLog`) при каждом вызове: кто
        ознакомился и когда (DOMAIN.md §9.2).

        Args:
            premise_id: UUID вводной.
            actor_user_id: кто ознакомился (пользователь из токена); может
                быть `None` у внутренних вызовов.

        Raises:
            ValueError: если вводная не найдена.
        """
        premise = await self._repo.get_by_id(premise_id)
        if premise is None:
            raise ValueError(f"Вводная {premise_id} не найдена")

        flag_changed = not premise.notified
        if flag_changed:
            premise.notified = True
            premise = await self._repo.save(premise)

        lifted_goal_ids = await self._sync_dependent_goals_after_acknowledgement(
            premise
        )
        await self._record_acknowledgement(
            premise,
            actor_user_id=actor_user_id,
            flag_changed=flag_changed,
            lifted_goal_ids=lifted_goal_ids,
        )
        return premise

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
                evidence |= evidence_fields(previous_data)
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

    async def _sync_dependent_goals_after_acknowledgement(
        self,
        premise: Premise,
    ) -> list[UUID]:
        """Снять сигнал «изменено молча» после ознакомления с изменением.

        Правило — `verdict_staleness.verdict_after_acknowledgement`:
        `changed_silently` → `requires_check`. Так `requires_check` становится
        достижимым в живом потоке для ранее подтверждённой цели, а признак
        `notified` — его входом. Без `goal_repo` шаг пропускается.

        Сигнал снимается только если ознакомление **покрывает все** вводные
        цели: у каждой вводной из `goal.premise_ids` должно быть
        `notified=True`. Иначе (цель связана с несколькими помещениями и
        ознакомились лишь с одним) вердикт остаётся `changed_silently` —
        самый сильный сигнал не гасится частичным действием. Вводная, которой
        нет в проекте (удалена, а связь осталась), покрытой не считается:
        доказать покрытие нельзя — сигнал сохраняется.

        Returns:
            ID целей, чей вердикт снят этим вызовом (для следа действия).
        """
        if self._goal_repo is None:
            return []

        premises = await self._repo.list_by_project(premise.project_id)
        covered = {p.id for p in premises if p.notified}

        lifted: list[UUID] = []
        goals = await self._goal_repo.list_by_project(premise.project_id)
        for goal in goals:
            if premise.id not in goal.premise_ids:
                continue
            new_status = verdict_after_acknowledgement(goal.verification_status)
            if new_status is None:
                continue
            uncovered = [
                pid for pid in goal.premise_ids if pid not in covered
            ]
            if uncovered:
                logger.info(
                    "Цель %s: сигнал «изменено молча» сохранён — ознакомление "
                    "с вводной %s не покрывает все вводные цели (не покрыто: %s)",
                    goal.id,
                    premise.id,
                    ", ".join(str(pid) for pid in uncovered),
                )
                continue
            previous = goal.verification_status
            goal.verification_status = new_status
            await self._goal_repo.save(goal)
            lifted.append(goal.id)
            logger.info(
                "Цель %s: ознакомление с изменением вводной %s: %s -> %s",
                goal.id,
                premise.id,
                previous,
                new_status,
            )
        return lifted

    async def _record_acknowledgement(
        self,
        premise: Premise,
        *,
        actor_user_id: UUID | None,
        flag_changed: bool,
        lifted_goal_ids: list[UUID],
    ) -> None:
        """Записать след ознакомления: лог всегда, журнал `AgentLog` — если есть.

        Лог не запасной вариант, а обязательный минимум: DOMAIN.md (стр. 144)
        требует следа у каждого действия системы, в том числе когда вердиктов
        целей не затронуто вовсе.
        """
        logger.info(
            "Ознакомление с изменением вводной %s: actor=%s, флаг изменён=%s, "
            "снят сигнал у целей: %s",
            premise.id,
            actor_user_id,
            flag_changed,
            ", ".join(str(gid) for gid in lifted_goal_ids) or "нет",
        )
        if self._agent_log_repo is None:
            return

        evidence: dict[str, Any] = {
            "notified": premise.notified,
            "flag_changed": flag_changed,
            "lifted_goal_ids": [str(gid) for gid in lifted_goal_ids],
        }
        entry = AgentLogEntry(
            action=self.ACTION_ACKNOWLEDGE,
            agent_name=self.AGENT_NAME,
            actor_user_id=actor_user_id,
            project_id=premise.project_id,
            entity_type="premise",
            entity_id=premise.id,
            result="success",
            evidence=evidence,
        )
        await self._agent_log_repo.save(entry)
