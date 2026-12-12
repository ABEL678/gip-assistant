"""Сид демо-данных сквозного прогона К3: идемпотентность и параметризация.

Сид (`backend/scripts/seed_demo_project.py`) — подготовка живого прогона
К3 (отчёт `reports/live_k3_e2e.md`), которая раньше делалась руками. Здесь
проверяется то, ради чего он существует:

* два последовательных запуска дают **тот же набор** объектов — повторный
  прогон ничего не создаёт (все счётчики `created` нулевые), число строк в
  хранилище не меняется;
* параметры командной строки действительно управляют результатом: код
  проекта, число разделов, наличие/отсутствие этапа и его `section_scope`;
* существующие объекты (проект с другим ГИПом, этап без
  `spine_external_id`) не перезаписываются и не дублируются.

Тест работает на in-memory фейках портов: живая БД не нужна (ни dev-, ни
тестовая не затрагиваются), а доменные сервисы (`ProjectService`,
`ensure_project_sections`) используются те же, что в бою и в скрипте.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from backend.scripts.seed_demo_project import (
    SeedOptions,
    seed_demo,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_section import ProjectSection
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    StageType,
    UserRole,
)


class FakeUserRepository:
    """`UserRepository` в памяти: пользователи по `email`."""

    def __init__(self) -> None:
        self.users: dict[UUID, object] = {}

    async def get_by_id(self, user_id: UUID):
        return self.users.get(user_id)

    async def get_by_telegram_id(self, telegram_id: int):
        return None

    async def get_by_email(self, email: str):
        return next(
            (user for user in self.users.values() if user.email == email),
            None,
        )

    async def get_all_with_telegram(self):
        return []

    async def save(self, user):
        self.users[user.id] = user
        return user


class FakeProjectRepository:
    """`ProjectRepository` в памяти: уникальность кода как `uq_projects_code`."""

    def __init__(self) -> None:
        self.projects: dict[UUID, Project] = {}

    async def get_by_id(self, project_id: UUID):
        return self.projects.get(project_id)

    async def get_by_code(self, code: str):
        return next(
            (
                project
                for project in self.projects.values()
                if project.code == code
            ),
            None,
        )

    async def get_all(self, limit: int = 100, offset: int = 0):
        return list(self.projects.values())[offset : offset + limit]

    async def get_by_member(
        self, user_id: UUID, limit: int = 100, offset: int = 0
    ):
        return []

    async def get_id_by_code(self, code: str):
        project = await self.get_by_code(code)
        return None if project is None else project.id

    async def save(self, project: Project):
        self.projects[project.id] = project
        return project

    async def delete(self, project_id: UUID) -> None:
        self.projects.pop(project_id, None)


class FakeProjectMemberRepository:
    """`ProjectMemberRepository` в памяти: ключ — пара «проект + пользователь»."""

    def __init__(self) -> None:
        self.members: dict[tuple[UUID, UUID], object] = {}

    async def get_by_id(self, member_id: UUID):
        return next(
            (
                member
                for member in self.members.values()
                if member.id == member_id
            ),
            None,
        )

    async def get_by_id_and_project(self, member_id, project_id):
        member = await self.get_by_id(member_id)
        if member is None or member.project_id != project_id:
            return None
        return member

    async def get_by_project(self, project_id: UUID):
        return [
            member
            for (member_project, _), member in self.members.items()
            if member_project == project_id
        ]

    async def get_by_project_and_user(self, project_id, user_id):
        return self.members.get((project_id, user_id))

    async def save(self, member):
        self.members[(member.project_id, member.user_id)] = member
        return member

    async def upsert(self, member):
        return await self.save(member)

    async def delete(self, member_id: UUID) -> None:
        for key, member in list(self.members.items()):
            if member.id == member_id:
                del self.members[key]


class FakeProjectSectionRepository:
    """`ProjectSectionRepository` в памяти: уникальность `(project_id, code)`."""

    def __init__(self) -> None:
        self.sections: dict[UUID, ProjectSection] = {}

    async def list_by_project(self, project_id: UUID):
        rows = [
            section
            for section in self.sections.values()
            if section.project_id == project_id
        ]
        return sorted(rows, key=lambda section: (section.order, section.code))

    async def get_by_project_and_code(self, project_id, code):
        return next(
            (
                section
                for section in self.sections.values()
                if section.project_id == project_id and section.code == code
            ),
            None,
        )

    async def list_codes(self, project_id: UUID):
        return [section.code for section in await self.list_by_project(project_id)]

    async def next_order(self, project_id: UUID) -> int:
        rows = await self.list_by_project(project_id)
        return max((section.order for section in rows), default=0) + 1

    async def list_fact_codes(self, project_id: UUID):
        return []

    async def save(self, section: ProjectSection):
        self.sections[section.id] = section
        return section


class FakeReleaseStageRepository:
    """`ReleaseStageRepository` в памяти: ключ — `spine_external_id`."""

    def __init__(self) -> None:
        self.stages: dict[UUID, object] = {}

    async def save(self, stage):
        if stage.id is None:
            raise AssertionError("этап должен приходить с id")
        self.stages[stage.id] = stage
        return stage

    async def get(self, stage_id: UUID):
        return self.stages.get(stage_id)

    async def list_by_project(self, project_id: UUID):
        return [
            stage
            for stage in self.stages.values()
            if stage.project_id == project_id
        ]

    async def get_by_spine_external_id(self, external_id: str):
        return next(
            (
                stage
                for stage in self.stages.values()
                if stage.spine_external_id == external_id
            ),
            None,
        )


class Repos:
    """Набор фейковых портов для одного прогона сида."""

    def __init__(self) -> None:
        self.users = FakeUserRepository()
        self.projects = FakeProjectRepository()
        self.members = FakeProjectMemberRepository()
        self.sections = FakeProjectSectionRepository()
        self.stages = FakeReleaseStageRepository()

    async def seed(self, options: SeedOptions):
        return await seed_demo(
            project_repo=self.projects,
            member_repo=self.members,
            user_repo=self.users,
            section_repo=self.sections,
            stage_repo=self.stages,
            options=options,
        )


def _snapshot(repos: Repos) -> dict[str, set]:
    """Набор объектов хранилища по естественным ключам (для сверки запусков)."""
    return {
        "projects": {(project.code, str(project.id)) for project in repos.projects.projects.values()},
        "members": {key for key in repos.members.members},
        "sections": {
            (section.project_id, section.code)
            for section in repos.sections.sections.values()
        },
        "stages": {
            (stage.spine_external_id, stage.name, stage.id)
            for stage in repos.stages.stages.values()
        },
    }


@pytest.mark.asyncio
async def test_two_runs_seed_the_same_set_without_duplicates():
    """Два последовательных запуска: второй ничего не создаёт (без дублей)."""
    repos = Repos()
    options = SeedOptions()

    first = await repos.seed(options)
    assert first.created["user"] == 1
    assert first.created["project"] == 1
    assert first.created["membership"] == 1
    assert first.created["sections"] == 13, "ПД-пресет: 13 разделов верхнего уровня"
    assert first.created["stages"] == 2
    after_first = _snapshot(repos)
    assert len(after_first["projects"]) == 1
    assert len(after_first["members"]) == 1
    assert len(after_first["sections"]) == 13
    assert len(after_first["stages"]) == 2

    second = await repos.seed(options)
    assert second.created == {
        "user": 0,
        "project": 0,
        "membership": 0,
        "sections": 0,
        "stages": 0,
    }, "повторный запуск не должен создавать объекты"
    assert second.existing == {
        "user": 1,
        "project": 1,
        "membership": 1,
        "sections": 13,
        "stages": 2,
    }, "повторный запуск должен узнать все объекты по естественным ключам"
    assert _snapshot(repos) == after_first, "набор объектов изменился"
    assert second.project_id == first.project_id
    assert second.stage_ids == first.stage_ids


@pytest.mark.asyncio
async def test_options_control_sections_and_stages():
    """Параметры управляют числом разделов, этапами и `section_scope`."""
    repos = Repos()
    options = SeedOptions(
        project_code="DEMO-343",
        section_count=3,
        stages=0,
    )

    report = await repos.seed(options)

    assert report.created["sections"] == 3
    assert report.created["stages"] == 0
    assert report.stage_ids == []
    assert [section.code for section in repos.sections.sections.values()] == [
        "ПЗ",
        "ПЗУ",
        "АР",
    ], "первые три раздела пресета в порядке пресета"
    project = next(iter(repos.projects.projects.values()))
    assert project.code == "DEMO-343"
    assert report.project_id == project.id


@pytest.mark.asyncio
async def test_single_stage_keeps_section_scope_from_option():
    """`--stages 1` + `--stage-section-scope`: один этап с заданной областью."""
    repos = Repos()
    options = SeedOptions(
        stages=1,
        stage_section_scope=("АР", "КР", "ОВ"),
    )

    report = await repos.seed(options)

    stages = list(repos.stages.stages.values())
    assert len(stages) == 1
    assert stages[0].section_codes == ["АР", "КР", "ОВ"]
    assert stages[0].stage is StageType.PD
    assert len(report.stage_ids) == 1
    assert report.stage_ids[0][0] == "gip-demo-demo-2026-stage-a"


@pytest.mark.asyncio
async def test_stage_with_foreign_external_id_is_reused_by_frame():
    """Этап живого прогона (свой `spine_external_id`) не дублируется.

    Живой прогон К3 создал этапы руками; после К2-синхронизации спайн выдал им
    `gip-stage-…`, которого сид знать не может. Такой этап узнаётся по рамке
    «даты + область» — иначе повторная подготовка добавила бы второй комплект
    этапов рядом с существующим (наблюдалось на dev-базе 16.12.2026).
    """
    repos = Repos()
    first = await repos.seed(SeedOptions(stages=0))
    project_id = first.project_id
    await repos.stages.save(
        ReleaseStage(
            project_id=project_id,
            name="K3-e2e этап ПД (область АР+КР)",
            stage=StageType.PD,
            planned_start_date=date(2026, 12, 15),
            planned_end_date=date(2026, 12, 21),
            section_codes=["АР", "КР"],
            spine_external_id="gip-stage-efc171edcc1e3ff9",
        )
    )

    report = await repos.seed(SeedOptions(stages=1))

    assert report.created["stages"] == 0, "этап под ту же рамку не создаётся заново"
    assert report.existing["stages"] == 1
    assert report.stage_ids == [
        ("gip-stage-efc171edcc1e3ff9", report.stage_ids[0][1])
    ]
    assert len(repos.stages.stages) == 1


@pytest.mark.asyncio
async def test_existing_project_with_foreign_gip_is_not_overwritten():
    """Чужой ГИП проекта не перебивается: предупреждение, а не второе `gip`."""
    repos = Repos()
    foreign_owner = await repos.users.save(
        SimpleNamespace(id=uuid4(), email="owner@example.com")
    )
    # Проект уже есть в базе с владельцем — сид не должен менять ни его, ни ГИПа.
    existing = await repos.projects.save(
        Project(
            name="Чужой проект",
            code="DEMO-2026",
            stage=StageType.PD,
            owner_user_id=foreign_owner.id,
        )
    )
    await repos.members.upsert(
        SimpleNamespace(
            id=uuid4(),
            project_id=existing.id,
            user_id=foreign_owner.id,
            role_in_project=ProjectMemberRole.GIP,
        )
    )

    report = await repos.seed(SeedOptions())

    assert report.created["project"] == 0
    assert report.created["membership"] == 0
    assert report.warnings and "другой ГИП" in report.warnings[0]
    gips = [
        member
        for member in repos.members.members.values()
        if member.role_in_project is ProjectMemberRole.GIP
    ]
    assert len(gips) == 1, "второго gip в проекте быть не должно"
    project = await repos.projects.get_by_code("DEMO-2026")
    assert project.owner_user_id == foreign_owner.id
    assert project.name == "Чужой проект"


@pytest.mark.asyncio
async def test_existing_user_role_is_not_changed_without_flag():
    """Роль существующего пользователя не меняется без `--grant-role`."""
    repos = Repos()
    user = SimpleNamespace(
        id=uuid4(),
        email="k3-e2e-gip@example.com",
        role=UserRole.OBSERVER,
    )
    repos.users.users[user.id] = user

    report = await repos.seed(SeedOptions())

    assert repos.users.users[user.id].role is UserRole.OBSERVER
    assert any("--grant-role" in warning for warning in report.warnings)

    await repos.seed(SeedOptions(grant_role=True))
    assert repos.users.users[user.id].role is UserRole.GIP
