"""Решение руководителя раздела: объём К4 + срок К2 → свои силы и субподряд.

Сервис склеивает три источника, которые уже есть в проекте, и ничего не
придумывает:

* объём работ раздела — снимок К4 (`stage_progress.burnup[]`, ключ
  `section_code`), принимается ГИПом с шага 5.3;
* договорный срок — `release_stages.planned_start_date/planned_end_date`
  (К2, «релиз-этап договора»);
* кто видит и кто решает — действующие привязки: глобальная роль
  (`UserRole.GIP`/`ADMIN`), членство `project_members` и дисциплины
  `project_member_sections` (шаг R1.4). Новых ролей не вводится: «руководитель
  раздела» — это участник проекта с дисциплиной, а не отдельная сущность.

Расчёт количества исполнителей — `executor_demand_service` (чистая формула).
Здесь только состав карточек, права и запись решения с историей.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.section_executor_plan import (
    ACTION_CREATED,
    ACTION_UPDATED,
    SectionExecutorPlan,
    SectionExecutorPlanHistory,
)
from backend.src.domain.entities.user import User
from backend.src.domain.ports.repositories import (
    ProjectMemberRepository,
    ProjectMemberSectionRepository,
    ProjectSectionRepository,
    ReleaseStageRepository,
    SectionExecutorPlanRepository,
    StageProgressRepository,
)
from backend.src.domain.services.executor_demand_service import (
    calculate_executor_demand,
    ensure_split_within_volume,
    explain_demand,
    not_available,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    SpineContract,
    UserRole,
)
from backend.src.domain.value_objects.executor_demand import (
    MAX_HOURS_PER_DAY,
    MIN_HOURS_PER_DAY,
    REASON_RESULT_OUT_OF_RANGE,
    WORK_HOURS_PER_DAY,
    ExecutorDemand,
    ExecutorPlanDeniedError,
    HoursPerDayOutOfRangeError,
    RequiredExecutorsOutOfRangeError,
)

#: Роли, которые видят планирование по всему проекту (границу проекта держит
#: изоляция `enforce_ownership`, а не это правило).
_FULL_VIEW_ROLES = frozenset({UserRole.GIP, UserRole.ORG_HEAD})


class StageNotFoundError(Exception):
    """Релиз-этап не найден в этом проекте."""


class SectionNotFoundError(Exception):
    """Раздел не найден в этом проекте."""


class PlanNotFoundError(Exception):
    """Решение по паре «этап + раздел» ещё не принималось."""


@dataclass(frozen=True)
class SectionPlanCard:
    """Карточка раздела для UI: спрос, решение, права и объяснение расчёта.

    Args:
        section: Раздел проекта (код — ключ стыковки с К4).
        demand: Расчёт количества исполнителей (`available`/`not_available`).
        forecast_acceptance_date: Прогноз приёмки из К4 — справка для сверки с
            договорным сроком; в расчёте не участвует.
        plan: Принятое решение руководителя, если оно есть.
        own_executors: Людей на «свои силы» по тому же расчёту.
        subcontract_executors: Людей на субподряд по тому же расчёту.
        can_edit: Актор вправе менять решение по этому разделу.
        explanation: Человеческое объяснение формулы и чисел подстановкой.
    """

    section: ProjectSection
    demand: ExecutorDemand
    forecast_acceptance_date: date | None
    plan: SectionExecutorPlan | None
    own_executors: int | None
    subcontract_executors: int | None
    can_edit: bool
    explanation: str


class SectionExecutorPlanService:
    """Планирование исполнителей по разделам этапа."""

    def __init__(
        self,
        *,
        stage_repo: ReleaseStageRepository,
        progress_repo: StageProgressRepository,
        section_repo: ProjectSectionRepository,
        member_repo: ProjectMemberRepository,
        member_section_repo: ProjectMemberSectionRepository,
        plan_repo: SectionExecutorPlanRepository,
    ) -> None:
        self._stage_repo = stage_repo
        self._progress_repo = progress_repo
        self._section_repo = section_repo
        self._member_repo = member_repo
        self._member_section_repo = member_section_repo
        self._plan_repo = plan_repo

    # ---------- чтение ----------

    async def list_cards(
        self,
        *,
        project_id: UUID,
        release_stage_id: UUID,
        actor: User,
        hours_per_day: Decimal = WORK_HOURS_PER_DAY,
        today: date | None = None,
    ) -> list[SectionPlanCard]:
        """Карточки разделов, видимые актору (руководитель — только свои).

        Raises:
            StageNotFoundError: этап не найден или принадлежит другому проекту.
            ExecutorPlanDeniedError: у актора нет ни роли ГИПа, ни дисциплины.
        """
        stage = await self._require_stage(project_id, release_stage_id)
        sections = await self._visible_sections(project_id, actor)
        volumes, forecast = await self._k4_facts(release_stage_id)
        plans = {
            plan.project_section_id: plan
            for plan in await self._plan_repo.list_by_stage(release_stage_id)
        }
        cards: list[SectionPlanCard] = []
        for section in sections:
            volume = volumes.get(section.code)
            try:
                demand = calculate_executor_demand(
                    norm_hours_total=volume["total"] if volume else None,
                    norm_hours_accepted=volume["accepted"] if volume else None,
                    planned_start_date=stage.planned_start_date,
                    planned_end_date=stage.planned_end_date,
                    today=today,
                    hours_per_day=hours_per_day,
                )
            except RequiredExecutorsOutOfRangeError as err:
                # Читать не запрещаем, но и правдоподобное число не выдумываем:
                # расчёт вне допустимого диапазона — состояние not_available.
                demand = not_available(
                    REASON_RESULT_OUT_OF_RANGE,
                    working_days=None,
                    hours_per_day=hours_per_day,
                    planned_start_date=stage.planned_start_date,
                    planned_end_date=stage.planned_end_date,
                    required_executors=err.required_executors,
                )
            plan = plans.get(section.id)
            cards.append(
                SectionPlanCard(
                    section=section,
                    demand=demand,
                    forecast_acceptance_date=forecast,
                    plan=plan,
                    own_executors=(
                        demand.executors_for_hours(plan.own_hours)
                        if plan is not None
                        else None
                    ),
                    subcontract_executors=(
                        demand.executors_for_hours(plan.subcontract_hours)
                        if plan is not None
                        else None
                    ),
                    can_edit=True,
                    explanation=explain_demand(
                        demand, section_code=section.code
                    ),
                )
            )
        return cards

    async def list_history(
        self,
        *,
        project_id: UUID,
        release_stage_id: UUID,
        project_section_id: UUID,
        actor: User,
    ) -> list[SectionExecutorPlanHistory]:
        """История решений по разделу (только для тех, кто его видит).

        Raises:
            StageNotFoundError: этап не найден в проекте.
            SectionNotFoundError: раздел не найден в проекте.
            ExecutorPlanDeniedError: раздел актору не виден.
            PlanNotFoundError: решения ещё не было (истории нет).
        """
        await self._require_stage(project_id, release_stage_id)
        section = await self._require_section(project_id, project_section_id)
        visible = await self._visible_sections(project_id, actor)
        if all(item.id != section.id for item in visible):
            raise ExecutorPlanDeniedError(
                f"раздел {section.code}: планирование исполнителей недоступно"
            )
        plan = await self._plan_repo.get(release_stage_id, project_section_id)
        if plan is None or plan.id is None:
            raise PlanNotFoundError(
                f"раздел {section.code}: решение по этому этапу ещё не принято"
            )
        return await self._plan_repo.list_history(plan.id)

    # ---------- запись ----------

    async def decide(
        self,
        *,
        project_id: UUID,
        release_stage_id: UUID,
        project_section_id: UUID,
        own_hours: Decimal,
        subcontract_hours: Decimal,
        actor: User,
        hours_per_day: Decimal | None = None,
        today: date | None = None,
    ) -> SectionPlanCard:
        """Записать решение руководителя с проверкой суммы и историей.

        Проверки по порядку: этап → раздел → право → объём. Сумма своих сил и
        субподряда не может превысить объём работ раздела; объём неизвестен —
        решение не принимается (проверять нечем).

        Норма рабочего дня — параметр ГИПа/договора, а не решения по разделу:
        задавать её вправе только ГИП проекта, руководитель организации или
        администратор (иначе `403`) и только в диапазоне
        `MIN_HOURS_PER_DAY..MAX_HOURS_PER_DAY` (иначе `422`). Без этого норма —
        управляемый делитель формулы, подделывающий снимок
        `required_executors` (`0.0001` ч давало 2 000 000 человек и
        необработанный 500 на `smallint`).

        Raises:
            StageNotFoundError: этап не найден в проекте.
            SectionNotFoundError: раздел не найден в проекте.
            ExecutorPlanDeniedError: актор не вправе решать за этот раздел или
                задавать норму рабочего дня.
            HoursPerDayOutOfRangeError: норма рабочего дня вне 1..24 ч.
            RequiredExecutorsOutOfRangeError: расчёт даёт больше
                `MAX_REQUIRED_EXECUTORS` исполнителей.
            VolumeNotAvailableError: объёма раздела нет в К4.
            NegativeHoursError: часы решения отрицательные.
            SplitExceedsVolumeError: сумма больше объёма.
        """
        stage = await self._require_stage(project_id, release_stage_id)
        section = await self._require_section(project_id, project_section_id)
        visible = await self._visible_sections(project_id, actor)
        if all(item.id != section.id for item in visible):
            raise ExecutorPlanDeniedError(
                f"раздел {section.code}: решение принимает его руководитель "
                "или ГИП проекта"
            )
        per_day = _resolve_hours_per_day(hours_per_day, actor)
        volumes, forecast = await self._k4_facts(release_stage_id)
        volume = volumes.get(section.code)
        volume_hours = volume["total"] if volume else None
        ensure_split_within_volume(
            norm_hours_total=volume_hours,
            own_hours=own_hours,
            subcontract_hours=subcontract_hours,
            section_code=section.code,
        )
        demand = calculate_executor_demand(
            norm_hours_total=volume_hours,
            norm_hours_accepted=volume["accepted"] if volume else None,
            planned_start_date=stage.planned_start_date,
            planned_end_date=stage.planned_end_date,
            today=today,
            hours_per_day=per_day,
        )

        existing = await self._plan_repo.get(
            release_stage_id, project_section_id
        )
        saved = await self._plan_repo.save(
            SectionExecutorPlan(
                id=existing.id if existing is not None else None,
                project_id=project_id,
                release_stage_id=release_stage_id,
                project_section_id=project_section_id,
                section_code=section.code,
                norm_hours_volume=volume_hours,
                required_executors=demand.required_executors,
                own_hours=own_hours,
                subcontract_hours=subcontract_hours,
                decided_by=actor.id,
            )
        )
        if saved.id is None:  # pragma: no cover - защита от репозитория
            raise PlanNotFoundError("решение не сохранилось: нет идентификатора")
        await self._plan_repo.add_history(
            SectionExecutorPlanHistory(
                plan_id=saved.id,
                action=ACTION_UPDATED if existing else ACTION_CREATED,
                old_own_hours=existing.own_hours if existing else None,
                old_subcontract_hours=(
                    existing.subcontract_hours if existing else None
                ),
                new_own_hours=own_hours,
                new_subcontract_hours=subcontract_hours,
                norm_hours_volume=volume_hours,
                changed_by=actor.id,
            )
        )
        return SectionPlanCard(
            section=section,
            demand=demand,
            forecast_acceptance_date=forecast,
            plan=saved,
            own_executors=demand.executors_for_hours(saved.own_hours),
            subcontract_executors=demand.executors_for_hours(
                saved.subcontract_hours
            ),
            can_edit=True,
            explanation=explain_demand(demand, section_code=section.code),
        )

    # ---------- helpers ----------

    async def _require_stage(self, project_id: UUID, release_stage_id: UUID):
        stage = await self._stage_repo.get(release_stage_id)
        if stage is None or stage.project_id != project_id:
            raise StageNotFoundError(
                f"релиз-этап не найден в проекте: {release_stage_id}"
            )
        return stage

    async def _require_section(self, project_id: UUID, section_id: UUID):
        section = await self._section_repo.get_by_id(section_id)
        if section is None or section.project_id != project_id:
            raise SectionNotFoundError(
                f"раздел не найден в проекте: {section_id}"
            )
        return section

    async def _visible_sections(
        self, project_id: UUID, actor: User
    ) -> list[ProjectSection]:
        """Разделы, за которые актор отвечает: ГИП проекта — все, руководитель — свои.

        «ГИП проекта» — это **проектная** роль участника
        (`project_members.role_in_project is ProjectMemberRole.GIP`), как во
        всём остальном проекте (`project_service.py`: передача владения,
        `project_member_service.py`: смена ГИПа). Глобальная роль — должность
        (`UserRole.GIP`/`ORG_HEAD`/администратор) и даёт полный обзор поверх
        этого правила.

        «Свои» — дисциплины из `project_member_sections` его членства (шаг
        R1.4): это единственная действующая связь «участник ↔ раздел», и она же
        используется выдачей дисциплин. Наблюдатель и любой другой участник без
        дисциплин планирование не видят (отказ, а не пустой список — иначе UI
        не отличил бы «нет разделов» от «не твоё»).
        """
        if actor.is_administrator() or actor.role in _FULL_VIEW_ROLES:
            return await self._section_repo.list_by_project(project_id)
        membership = await self._member_repo.get_by_project_and_user(
            project_id, actor.id
        )
        if membership is None:
            raise ExecutorPlanDeniedError(
                "планирование исполнителей доступно участникам проекта"
            )
        if membership.role_in_project is ProjectMemberRole.GIP:
            # ГИП проекта, назначенный привязкой проекта (штатный сценарий:
            # глобальная роль — должность, проектная — роль в проекте).
            return await self._section_repo.list_by_project(project_id)
        if membership.role_in_project is not ProjectMemberRole.GROUP_LEAD:
            raise ExecutorPlanDeniedError(
                "планирование исполнителей доступно ГИПу проекта и "
                "руководителям разделов"
            )
        return await self._member_section_repo.list_sections(membership.id)

    async def _k4_facts(
        self, release_stage_id: UUID
    ) -> tuple[dict[str, dict[str, Decimal]], date | None]:
        """Объём по разделам из последнего снимка К4 и прогноз приёмки.

        Возвращает `({code: {"total", "accepted"}}, forecast_acceptance_date)`.
        Пустой словарь — К4 по этапу ещё не принимался: расчёт честно уйдёт в
        `not_available/no_volume`, а не в ноль.
        """
        rows = await self._progress_repo.list_by_stage(
            release_stage_id, contract=SpineContract.K4
        )
        latest = self._latest_k4(rows)
        if latest is None:
            return {}, None
        volumes: dict[str, dict[str, Decimal]] = {}
        for raw in latest.burnup or []:
            if not isinstance(raw, dict):
                continue
            code = raw.get("section_code")
            if not isinstance(code, str) or not code:
                continue
            total = _to_decimal(raw.get("total_norm_hours"))
            accepted = _to_decimal(raw.get("accepted_norm_hours"))
            if total is None:
                continue
            volumes[code] = {
                "total": total,
                "accepted": accepted or Decimal("0"),
            }
        return volumes, latest.forecast_acceptance_date

    @staticmethod
    def _latest_k4(rows: list[Any]):
        """Последний снимок К4 по (received_at, created_at) — как в обзоре этапа."""
        if not rows:
            return None
        return max(
            rows,
            key=lambda row: (
                row.received_at or datetime.min,
                row.created_at or datetime.min,
            ),
        )


def _resolve_hours_per_day(
    hours_per_day: Decimal | None, actor: User
) -> Decimal:
    """Норма рабочего дня решения: кто вправе её задать и в каких границах.

    Норма — параметр ГИПа/договора (решение владельца: числа спускает ГИП, а
    руководитель раздела распределяет объём), поэтому `None` означает «не
    задана» и берётся норма по умолчанию `WORK_HOURS_PER_DAY`. Явно переданную
    норму принимаем только от ГИПа проекта/руководителя организации/
    администратора и только в диапазоне `MIN_HOURS_PER_DAY..MAX_HOURS_PER_DAY`.

    Raises:
        ExecutorPlanDeniedError: роль не вправе задавать норму (403).
        HoursPerDayOutOfRangeError: норма вне диапазона 1..24 ч (422).
    """
    if hours_per_day is None:
        return WORK_HOURS_PER_DAY
    if not (actor.is_administrator() or actor.role in _FULL_VIEW_ROLES):
        raise ExecutorPlanDeniedError(
            "норму рабочего дня задаёт ГИП проекта: руководитель раздела "
            "распределяет объём, но не пересчитывает людей"
        )
    if not (MIN_HOURS_PER_DAY <= hours_per_day <= MAX_HOURS_PER_DAY):
        raise HoursPerDayOutOfRangeError(hours_per_day)
    return hours_per_day


def _to_decimal(value: Any) -> Decimal | None:
    """Decimal из JSONB-значения (`str`, `int`, `float`); `None` — мусор."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
