"""Тесты сервиса планирования исполнителей (решение владельца).

Решение владельца (дословно): «скорость считается на основании объема работ,
далее в ГИП она должна сопоставляться с договорными сроками и вычисляется
количество исполнителей, оно спускается Руководителям разделов и они
определяют, какая часть работ будет выполнена собственными силами, а какая
должна быть отдана на субподряд».

Проверяются три вещи, без которых фича не работает:

* **расчёт** доходит до карточки раздела и объясняется (`explanation`), а
  нехватка данных даёт `not_available` с причиной, а не ноль;
* **свой раздел**: ГИП видит все разделы проекта, руководитель — только свои
  дисциплины, посторонний получает отказ;
* **решение** (свои силы / субподряд) проверяется против объёма и пишется в
  историю с автором и временем.

Репозитории — ручные фейки в памяти: домен и сервис от БД не зависят, а
фейк позволяет проверить, что при отказе валидации **ничего не записано**.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.section_executor_plan import (
    ACTION_CREATED,
    ACTION_UPDATED,
    SectionExecutorPlan,
    SectionExecutorPlanHistory,
)
from backend.src.domain.entities.stage_progress import StageProgress
from backend.src.domain.entities.user import User
from backend.src.domain.services.section_executor_plan_service import (
    PlanNotFoundError,
    SectionExecutorPlanService,
    StageNotFoundError,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    ReleaseStageStatus,
    SpineContract,
    StageType,
    UserRole,
)
from backend.src.domain.value_objects.executor_demand import (
    REASON_NO_CONTRACT_DATES,
    REASON_NO_VOLUME,
    ExecutorDemandState,
    ExecutorPlanDeniedError,
    HoursPerDayOutOfRangeError,
    SplitExceedsVolumeError,
    VolumeNotAvailableError,
)

#: Понедельник и пятница одной недели: 5 рабочих дней × 8 ч = 40 ч на человека.
MONDAY = date(2027, 3, 1)
FRIDAY = date(2027, 3, 5)

PROJECT_ID = uuid4()


# ---------------------------------------------------------------------------
# Фейки репозиториев (в памяти)
# ---------------------------------------------------------------------------


class _StageRepo:
    def __init__(self, stage: ReleaseStage | None) -> None:
        self.stage = stage

    async def get(self, stage_id: UUID) -> ReleaseStage | None:
        if self.stage is None or self.stage.id != stage_id:
            return None
        return self.stage


class _ProgressRepo:
    def __init__(self, rows: list[StageProgress]) -> None:
        self.rows = rows
        self.calls: list[tuple[UUID, SpineContract | None]] = []

    async def list_by_stage(
        self, release_stage_id: UUID, *, contract: SpineContract | None = None
    ) -> list[StageProgress]:
        self.calls.append((release_stage_id, contract))
        return [
            row
            for row in self.rows
            if row.release_stage_id == release_stage_id
            and (contract is None or row.contract is contract)
        ]


class _SectionRepo:
    def __init__(self, sections: list[ProjectSection]) -> None:
        self.sections = sections

    async def get_by_id(self, section_id: UUID) -> ProjectSection | None:
        return next((s for s in self.sections if s.id == section_id), None)

    async def list_by_project(self, project_id: UUID) -> list[ProjectSection]:
        return [s for s in self.sections if s.project_id == project_id]


class _MemberRepo:
    def __init__(self, membership: ProjectMember | None) -> None:
        self.membership = membership

    async def get_by_project_and_user(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMember | None:
        if (
            self.membership is None
            or self.membership.project_id != project_id
            or self.membership.user_id != user_id
        ):
            return None
        return self.membership


class _MemberSectionRepo:
    def __init__(self, sections: list[ProjectSection]) -> None:
        self.sections = sections

    async def list_sections(self, member_id: UUID) -> list[ProjectSection]:
        return self.sections


class _PlanRepo:
    """Решения и их история в памяти (пара «этап + раздел» — ключ)."""

    def __init__(self) -> None:
        self.plans: dict[tuple[UUID, UUID], SectionExecutorPlan] = {}
        self.history: list[SectionExecutorPlanHistory] = []

    async def get(
        self, release_stage_id: UUID, project_section_id: UUID
    ) -> SectionExecutorPlan | None:
        return self.plans.get((release_stage_id, project_section_id))

    async def list_by_stage(
        self, release_stage_id: UUID
    ) -> list[SectionExecutorPlan]:
        return [
            plan
            for (stage_id, _), plan in self.plans.items()
            if stage_id == release_stage_id
        ]

    async def save(self, plan: SectionExecutorPlan) -> SectionExecutorPlan:
        stored = SectionExecutorPlan(
            id=plan.id or uuid4(),
            project_id=plan.project_id,
            release_stage_id=plan.release_stage_id,
            project_section_id=plan.project_section_id,
            section_code=plan.section_code,
            norm_hours_volume=plan.norm_hours_volume,
            required_executors=plan.required_executors,
            own_hours=plan.own_hours,
            subcontract_hours=plan.subcontract_hours,
            decided_by=plan.decided_by,
            decided_at=plan.decided_at or datetime.now(UTC),
        )
        self.plans[(plan.release_stage_id, plan.project_section_id)] = stored
        return stored

    async def add_history(self, entry: SectionExecutorPlanHistory) -> None:
        self.history.append(
            SectionExecutorPlanHistory(
                id=entry.id or uuid4(),
                plan_id=entry.plan_id,
                action=entry.action,
                old_own_hours=entry.old_own_hours,
                old_subcontract_hours=entry.old_subcontract_hours,
                new_own_hours=entry.new_own_hours,
                new_subcontract_hours=entry.new_subcontract_hours,
                norm_hours_volume=entry.norm_hours_volume,
                changed_by=entry.changed_by,
                changed_at=entry.changed_at or datetime.now(UTC),
            )
        )

    async def list_history(
        self, plan_id: UUID
    ) -> list[SectionExecutorPlanHistory]:
        return [entry for entry in self.history if entry.plan_id == plan_id]


# ---------------------------------------------------------------------------
# Сборка мира
# ---------------------------------------------------------------------------


def _stage(
    *,
    project_id: UUID = PROJECT_ID,
    start: date | None = MONDAY,
    end: date | None = FRIDAY,
) -> ReleaseStage:
    return ReleaseStage(
        project_id=project_id,
        name="Этап ПД по договору",
        stage=StageType.PD,
        status=ReleaseStageStatus.IN_PROGRESS,
        planned_start_date=start,
        planned_end_date=end,
        section_codes=["АР", "КЖ"],
    )


def _section(code: str, order: int) -> ProjectSection:
    return ProjectSection(
        project_id=PROJECT_ID,
        code=code,
        name=f"Раздел {code}",
        order=order,
    )


def _k4(
    stage_id: UUID,
    *,
    burnup: list[dict] | None = None,
    forecast: date | None = None,
) -> StageProgress:
    return StageProgress(
        release_stage_id=stage_id,
        contract=SpineContract.K4,
        external_id="K4-1",
        payload_version="2.7",
        burnup=(
            burnup
            if burnup is not None
            else [
                {
                    "section_code": "АР",
                    "total_norm_hours": 800,
                    "accepted_norm_hours": 0,
                }
            ]
        ),
        forecast_acceptance_date=forecast,
        received_at=datetime(2027, 1, 10, tzinfo=UTC),
    )


def _user(role: UserRole = UserRole.GIP, *, user_id: UUID | None = None) -> User:
    return User(id=user_id or uuid4(), name="Актор", role=role)


def _service(
    *,
    stage: ReleaseStage,
    sections: list[ProjectSection],
    k4_rows: list[StageProgress],
    actor: User,
    membership: ProjectMember | None,
    own_sections: list[ProjectSection] | None = None,
    plan_repo: _PlanRepo | None = None,
) -> tuple[SectionExecutorPlanService, _PlanRepo, _ProgressRepo]:
    repo = plan_repo or _PlanRepo()
    progress = _ProgressRepo(k4_rows)
    service = SectionExecutorPlanService(
        stage_repo=_StageRepo(stage),
        progress_repo=progress,
        section_repo=_SectionRepo(sections),
        member_repo=_MemberRepo(membership),
        member_section_repo=_MemberSectionRepo(
            own_sections if own_sections is not None else sections
        ),
        plan_repo=repo,
    )
    return service, repo, progress


# ---------------------------------------------------------------------------
# Чтение: расчёт и объяснение
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_gip_card_contains_demand_and_explanation() -> None:
    """ГИП видит раздел с расчётом: 800 ч / (5 дней × 8 ч) = 20 человек."""
    stage = _stage()
    section = _section("АР", 1)
    service, _, progress = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id, forecast=date(2027, 3, 9))],
        actor=_user(),
        membership=None,
    )

    cards = await service.list_cards(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        actor=_user(),
        today=MONDAY,
    )

    assert len(cards) == 1
    card = cards[0]
    assert card.demand.state is ExecutorDemandState.AVAILABLE
    assert card.demand.working_days == 5
    assert card.demand.available_hours == Decimal("40.00")
    assert card.demand.required_executors == 20
    # Формула объяснена подстановкой — «откуда 20» проверяемо.
    assert "800" in card.explanation
    assert "20" in card.explanation
    # Прогноз СОД — справка для сверки с договорным сроком, не делитель.
    assert card.forecast_acceptance_date == date(2027, 3, 9)
    assert progress.calls == [(stage.id, SpineContract.K4)]


@pytest.mark.asyncio(loop_scope="function")
async def test_no_k4_volume_is_not_available_not_zero() -> None:
    """К4 по этапу нет — `not_available/no_volume`, а не 0 исполнителей."""
    stage = _stage()
    section = _section("АР", 1)
    service, _, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[],
        actor=_user(),
        membership=None,
    )

    cards = await service.list_cards(
        project_id=PROJECT_ID, release_stage_id=stage.id, actor=_user()
    )

    demand = cards[0].demand
    assert demand.state is ExecutorDemandState.NOT_AVAILABLE
    assert demand.reason == REASON_NO_VOLUME
    assert demand.required_executors is None
    assert demand.reason_text
    # Причина не стирает известные данные: срок есть и показан.
    assert demand.working_days == 5


@pytest.mark.asyncio(loop_scope="function")
async def test_no_contract_dates_is_not_available() -> None:
    """Без договорных дат этапа расчёт невозможен — причина названа."""
    stage = _stage(start=None, end=None)
    section = _section("АР", 1)
    service, _, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=_user(),
        membership=None,
    )

    cards = await service.list_cards(
        project_id=PROJECT_ID, release_stage_id=stage.id, actor=_user()
    )

    assert cards[0].demand.reason == REASON_NO_CONTRACT_DATES
    assert cards[0].demand.required_executors is None


# ---------------------------------------------------------------------------
# «Свой раздел»
# ---------------------------------------------------------------------------


def _lead(own_sections: list[ProjectSection]) -> tuple[User, list[ProjectSection]]:
    """Актор-руководитель раздела и его дисциплины (`project_member_sections`)."""
    return _user(UserRole.GROUP_LEAD), own_sections


@pytest.mark.asyncio(loop_scope="function")
async def test_section_lead_sees_only_own_section() -> None:
    """Руководитель раздела видит расчёт по своему разделу, чужих в списке нет."""
    stage = _stage()
    own, foreign = _section("АР", 1), _section("КЖ", 2)
    user, own_sections = _lead([own])
    service, _, _ = _service(
        stage=stage,
        sections=[own, foreign],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.GROUP_LEAD,
        ),
        own_sections=own_sections,
    )

    cards = await service.list_cards(
        project_id=PROJECT_ID, release_stage_id=stage.id, actor=user
    )

    assert [card.section.code for card in cards] == ["АР"]


@pytest.mark.asyncio(loop_scope="function")
async def test_section_lead_cannot_decide_foreign_section() -> None:
    """Решение по чужому разделу — отказ (403), а не «тихо записалось»."""
    stage = _stage()
    own, foreign = _section("АР", 1), _section("КЖ", 2)
    user, own_sections = _lead([own])
    service, repo, _ = _service(
        stage=stage,
        sections=[own, foreign],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.GROUP_LEAD,
        ),
        own_sections=own_sections,
    )

    with pytest.raises(ExecutorPlanDeniedError):
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=foreign.id,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("5"),
            actor=user,
        )
    assert repo.plans == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_member_without_lead_role_is_denied() -> None:
    """Участник без роли руководителя раздела (наблюдатель) не планирует."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user(UserRole.OBSERVER)
    service, _, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.OBSERVER,
        ),
    )

    with pytest.raises(ExecutorPlanDeniedError):
        await service.list_cards(
            project_id=PROJECT_ID, release_stage_id=stage.id, actor=user
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_non_member_is_denied() -> None:
    """Вне проекта планирования нет: отказ, а не пустой список."""
    stage = _stage()
    user = _user(UserRole.OBSERVER)
    service, _, _ = _service(
        stage=stage,
        sections=[_section("АР", 1)],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    with pytest.raises(ExecutorPlanDeniedError):
        await service.list_cards(
            project_id=PROJECT_ID, release_stage_id=stage.id, actor=user
        )


@pytest.mark.asyncio(loop_scope="function")
async def test_foreign_stage_is_not_found() -> None:
    """Этап другого проекта — 404-семантика, а не «чужой этап посчитан»."""
    stage = _stage(project_id=uuid4())
    service, _, _ = _service(
        stage=stage,
        sections=[_section("АР", 1)],
        k4_rows=[_k4(stage.id)],
        actor=_user(),
        membership=None,
    )

    with pytest.raises(StageNotFoundError):
        await service.list_cards(
            project_id=PROJECT_ID, release_stage_id=stage.id, actor=_user()
        )


# ---------------------------------------------------------------------------
# Запись решения: свои силы / субподряд + история
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_decide_within_volume_saves_plan_and_history() -> None:
    """60 ч своими силами + 40 ч субподряда при объёме 800 — принято и в истории."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    card = await service.decide(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        project_section_id=section.id,
        own_hours=Decimal("100"),
        subcontract_hours=Decimal("40"),
        actor=user,
        today=MONDAY,
    )

    assert card.plan is not None
    assert card.plan.own_hours == Decimal("100")
    assert card.plan.subcontract_hours == Decimal("40")
    assert card.plan.norm_hours_volume == Decimal("800")
    assert card.plan.required_executors == 20
    # Часы руководителя пересчитаны в людей той же шкалой (ceil по 40 ч).
    assert card.own_executors == 3
    assert card.subcontract_executors == 1

    assert len(repo.history) == 1
    entry = repo.history[0]
    assert entry.action == ACTION_CREATED
    assert entry.old_own_hours is None
    assert entry.new_own_hours == Decimal("100")
    assert entry.changed_by == user.id
    assert entry.changed_at is not None


@pytest.mark.asyncio(loop_scope="function")
async def test_second_decision_records_old_hours_and_updated_action() -> None:
    """Повторное решение — обновление с «было → стало», а не вторая строка."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    await service.decide(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        project_section_id=section.id,
        own_hours=Decimal("100"),
        subcontract_hours=Decimal("40"),
        actor=user,
        today=MONDAY,
    )
    await service.decide(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        project_section_id=section.id,
        own_hours=Decimal("200"),
        subcontract_hours=Decimal("100"),
        actor=user,
        today=MONDAY,
    )

    assert len(repo.plans) == 1
    assert len(repo.history) == 2
    updated = repo.history[1]
    assert updated.action == ACTION_UPDATED
    assert updated.old_own_hours == Decimal("100")
    assert updated.old_subcontract_hours == Decimal("40")
    assert updated.new_own_hours == Decimal("200")


@pytest.mark.asyncio(loop_scope="function")
async def test_decide_above_volume_is_rejected_and_nothing_saved() -> None:
    """Сумма больше объёма — отказ (409-семантика) и пустой репозиторий."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    with pytest.raises(SplitExceedsVolumeError) as err:
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            own_hours=Decimal("700"),
            subcontract_hours=Decimal("200"),
            actor=user,
            today=MONDAY,
        )
    assert err.value.volume_hours == Decimal("800")
    assert repo.plans == {}
    assert repo.history == []


@pytest.mark.asyncio(loop_scope="function")
async def test_decide_without_volume_is_rejected() -> None:
    """Объёма нет (К4 без строки раздела) — решение не принимается."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id, burnup=[])],
        actor=user,
        membership=None,
    )

    with pytest.raises(VolumeNotAvailableError):
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("5"),
            actor=user,
            today=MONDAY,
        )
    assert repo.plans == {}


# ---------------------------------------------------------------------------
# История: чтение
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_history_after_two_decisions() -> None:
    """История отдаётся по решению, от старого к новому, с автором."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, _, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )
    for own in (Decimal("100"), Decimal("300")):
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            own_hours=own,
            subcontract_hours=Decimal("0"),
            actor=user,
            today=MONDAY,
        )

    history = await service.list_history(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        project_section_id=section.id,
        actor=user,
    )

    assert [entry.action for entry in history] == [ACTION_CREATED, ACTION_UPDATED]
    assert [entry.new_own_hours for entry in history] == [
        Decimal("100"),
        Decimal("300"),
    ]
    assert {entry.changed_by for entry in history} == {user.id}


@pytest.mark.asyncio(loop_scope="function")
async def test_history_before_any_decision_is_not_found() -> None:
    """Решения ещё не было — история не выдумывается (404-семантика)."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, _, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    with pytest.raises(PlanNotFoundError):
        await service.list_history(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            actor=user,
        )


# ---------------------------------------------------------------------------
# Правки по аудиту: источник «ГИП проекта» и роль нормы рабочего дня
# ---------------------------------------------------------------------------


@pytest.mark.asyncio(loop_scope="function")
async def test_project_gip_by_membership_sees_all_sections() -> None:
    """ГИП проекта — `project_members.role_in_project = gip`, а не глобальная роль.

    Штатный сценарий: глобальная роль — должность (`group_lead`), проектная —
    `gip`. До правки такой участник получал 403 на всех разделах своего же
    проекта (аудит I-1), хотя во всём проекте ГИП определяется этой привязкой
    (`project_service.py`, `project_member_service.py`).
    """
    stage = _stage()
    own, foreign = _section("АР", 1), _section("КЖ", 2)
    user = _user(UserRole.GROUP_LEAD)
    service, _, _ = _service(
        stage=stage,
        sections=[own, foreign],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.GIP,
        ),
        own_sections=[own],
    )

    cards = await service.list_cards(
        project_id=PROJECT_ID, release_stage_id=stage.id, actor=user
    )

    assert [card.section.code for card in cards] == ["АР", "КЖ"]


@pytest.mark.asyncio(loop_scope="function")
async def test_project_gip_by_membership_can_decide_foreign_section() -> None:
    """ГИП проекта по привязке решает за любой раздел проекта (не 403)."""
    stage = _stage()
    own, foreign = _section("АР", 1), _section("КЖ", 2)
    user = _user(UserRole.GROUP_LEAD)
    service, repo, _ = _service(
        stage=stage,
        sections=[own, foreign],
        k4_rows=[
            _k4(
                stage.id,
                burnup=[
                    {"section_code": "АР", "total_norm_hours": 800, "accepted_norm_hours": 0},
                    {"section_code": "КЖ", "total_norm_hours": 400, "accepted_norm_hours": 0},
                ],
            )
        ],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.GIP,
        ),
        own_sections=[own],
    )

    card = await service.decide(
        project_id=PROJECT_ID,
        release_stage_id=stage.id,
        project_section_id=foreign.id,
        own_hours=Decimal("100"),
        subcontract_hours=Decimal("0"),
        actor=user,
        today=MONDAY,
    )

    assert card.section.code == "КЖ"
    assert len(repo.plans) == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_section_lead_cannot_set_hours_per_day() -> None:
    """Норму рабочего дня задаёт ГИП: руководителю раздела — отказ (403)."""
    stage = _stage()
    section = _section("АР", 1)
    user, own_sections = _lead([section])
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=ProjectMember(
            project_id=PROJECT_ID,
            user_id=user.id,
            role_in_project=ProjectMemberRole.GROUP_LEAD,
        ),
        own_sections=own_sections,
    )

    with pytest.raises(ExecutorPlanDeniedError):
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("5"),
            actor=user,
            hours_per_day=Decimal("4"),
            today=MONDAY,
        )
    assert repo.plans == {}


@pytest.mark.asyncio(loop_scope="function")
async def test_gip_hours_per_day_out_of_range_is_rejected() -> None:
    """Даже ГИП не может задать норму вне 1..24 ч: делитель не подделывается."""
    stage = _stage()
    section = _section("АР", 1)
    user = _user()
    service, repo, _ = _service(
        stage=stage,
        sections=[section],
        k4_rows=[_k4(stage.id)],
        actor=user,
        membership=None,
    )

    with pytest.raises(HoursPerDayOutOfRangeError):
        await service.decide(
            project_id=PROJECT_ID,
            release_stage_id=stage.id,
            project_section_id=section.id,
            own_hours=Decimal("10"),
            subcontract_hours=Decimal("0"),
            actor=user,
            hours_per_day=Decimal("0.0001"),
            today=MONDAY,
        )
    assert repo.plans == {}
