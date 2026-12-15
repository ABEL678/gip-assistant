"""Тесты RaciService: инварианты, замена ролей, автопредложение (шаг 1.2).

Без БД: порты подменены фейками, поэтому тест проверяет домен (инварианты
`validate_raci_invariants`, правила предложения), а не SQL.
"""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.raci_assignment import (
    RaciAssignment,
    RaciInvariantError,
)
from backend.src.domain.entities.task import Task
from backend.src.domain.services.raci_service import (
    RaciRoleSpec,
    RaciService,
    RaciTaskNotFoundError,
)
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RaciObjectType,
    RaciRole,
)

PROJECT_ID = uuid4()


class FakeRaciRepo:
    """Репозиторий ролей в памяти."""

    def __init__(self) -> None:
        self.rows: dict[tuple, list[RaciAssignment]] = {}
        self.replace_calls: int = 0

    async def list_for_object(self, object_type, object_id):
        return list(self.rows.get((object_type, object_id), []))

    async def list_by_project(self, project_id):
        return [row for rows in self.rows.values() for row in rows]

    async def replace_for_object(self, object_type, object_id, assignments):
        self.replace_calls += 1
        self.rows[(object_type, object_id)] = list(assignments)
        return list(assignments)

    async def save(self, assignment):
        return assignment


class FakeTaskRepo:
    def __init__(self, tasks: list[Task]) -> None:
        self._tasks = {task.id: task for task in tasks}

    async def get_by_id(self, task_id):
        return self._tasks.get(task_id)


class FakeMemberRepo:
    def __init__(self, members: list[ProjectMember]) -> None:
        self._members = members

    async def get_by_project(self, project_id):
        return list(self._members)


class FakeMemberSectionRepo:
    def __init__(self, codes: dict[UUID, list[str]]) -> None:
        self._codes = codes

    async def list_sections(self, member_id):
        return [SimpleNamespace(code=code) for code in self._codes.get(member_id, [])]


class FakeSectionRepo:
    def __init__(self, codes: list[str]) -> None:
        self._codes = codes

    async def list_codes(self, project_id):
        return list(self._codes)


class FakeUserRepo:
    def __init__(self, known: list[UUID]) -> None:
        self._known = set(known)

    async def get_by_id(self, user_id):
        if user_id in self._known:
            return SimpleNamespace(id=user_id)
        return None


def _task(**kwargs) -> Task:
    base = {
        "project_id": PROJECT_ID,
        "title": "Разработать раздел АР",
        "section_code": "АР",
        "to_section_code": "КР",
    }
    base.update(kwargs)
    return Task(**base)


def _service(
    tasks: list[Task],
    *,
    users: list[UUID] | None = None,
    section_codes: list[str] | None = None,
    members: list[ProjectMember] | None = None,
    member_codes: dict[UUID, list[str]] | None = None,
) -> tuple[RaciService, FakeRaciRepo]:
    raci_repo = FakeRaciRepo()
    service = RaciService(
        raci_repo=raci_repo,
        task_repo=FakeTaskRepo(tasks),
        member_repo=FakeMemberRepo(members or []),
        member_section_repo=FakeMemberSectionRepo(member_codes or {}),
        section_repo=FakeSectionRepo(section_codes or ["АР", "КР"]),
        user_repo=FakeUserRepo(users or []),
    )
    return service, raci_repo


@pytest.mark.asyncio
async def test_replace_roles_saves_valid_set():
    """Валидный набор (один A + C на раздел) сохранён целиком."""
    task = _task()
    user_id = uuid4()
    service, repo = _service([task], users=[user_id])

    view = await service.replace_task_roles(
        task.id,
        [
            RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=user_id),
            RaciRoleSpec(role=RaciRole.CONSULTED, section_code=" АР "),
        ],
    )

    assert repo.replace_calls == 1
    assert len(view.assignments) == 2
    roles = {item.role for item in view.assignments}
    assert roles == {RaciRole.ACCOUNTABLE, RaciRole.CONSULTED}
    consulted = next(
        item for item in view.assignments if item.role == RaciRole.CONSULTED
    )
    assert consulted.section_code == "АР"  # пробелы сняты
    assert all(
        item.project_id == PROJECT_ID
        and item.object_type == RaciObjectType.TASK
        and item.object_id == task.id
        for item in view.assignments
    )


@pytest.mark.asyncio
async def test_rejects_two_accountables():
    """Два accountable на задачу — 422 на границе (инвариант шаг 1.1)."""
    task = _task()
    first, second = uuid4(), uuid4()
    service, repo = _service([task], users=[first, second])

    with pytest.raises(RaciInvariantError, match="ровно один accountable"):
        await service.replace_task_roles(
            task.id,
            [
                RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=first),
                RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=second),
            ],
        )
    assert repo.replace_calls == 0


@pytest.mark.asyncio
async def test_rejects_no_accountable():
    """Без accountable набор не принимается."""
    task = _task()
    service, repo = _service([task])

    with pytest.raises(RaciInvariantError, match="ровно один accountable"):
        await service.replace_task_roles(
            task.id,
            [RaciRoleSpec(role=RaciRole.INFORMED, section_code="АР")],
        )
    assert repo.replace_calls == 0


@pytest.mark.asyncio
async def test_rejects_role_without_subject_and_with_two_subjects():
    """У роли ровно один субъект: ни одного или оба — отказ."""
    task = _task()
    user_id = uuid4()
    service, _repo = _service([task], users=[user_id])

    with pytest.raises(RaciInvariantError, match="ровно один субъект"):
        await service.replace_task_roles(
            task.id,
            [
                RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=user_id),
                RaciRoleSpec(role=RaciRole.INFORMED),
            ],
        )
    with pytest.raises(RaciInvariantError, match="ровно один субъект"):
        await service.replace_task_roles(
            task.id,
            [
                RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=user_id),
                RaciRoleSpec(
                    role=RaciRole.INFORMED, user_id=user_id, section_code="АР"
                ),
            ],
        )


@pytest.mark.asyncio
async def test_rejects_duplicate_role():
    """Дубль роли одному субъекту — отказ (уникальность в БД — второй рубеж)."""
    task = _task()
    service, _repo = _service([task])

    with pytest.raises(RaciInvariantError, match="дублируется"):
        await service.replace_task_roles(
            task.id,
            [
                RaciRoleSpec(role=RaciRole.ACCOUNTABLE, section_code="АР"),
                RaciRoleSpec(role=RaciRole.CONSULTED, section_code="КР"),
                RaciRoleSpec(role=RaciRole.CONSULTED, section_code="КР"),
            ],
        )


@pytest.mark.asyncio
async def test_rejects_unknown_user_and_section():
    """Субъект роли обязан существовать: users / разделы проекта."""
    task = _task()
    service, repo = _service([task], users=[], section_codes=["АР"])

    with pytest.raises(RaciInvariantError, match="пользователь не найден"):
        await service.replace_task_roles(
            task.id,
            [RaciRoleSpec(role=RaciRole.ACCOUNTABLE, user_id=uuid4())],
        )
    with pytest.raises(RaciInvariantError, match="неизвестный код раздела"):
        await service.replace_task_roles(
            task.id,
            [RaciRoleSpec(role=RaciRole.ACCOUNTABLE, section_code="НЕТ")],
        )
    assert repo.replace_calls == 0


@pytest.mark.asyncio
async def test_task_not_found():
    """Неизвестная задача — отдельный домен-отказ (API отвечает 404)."""
    service, _repo = _service([])
    with pytest.raises(RaciTaskNotFoundError):
        await service.get_task_roles(uuid4())


@pytest.mark.asyncio
async def test_suggestions_by_sections_and_members_not_persisted():
    """Автопредложение: A — раздел-получатель, C — раздел-источник, I — ГИП."""
    task = _task(section_code="АР", to_section_code="КР")
    target_member = ProjectMember(
        project_id=PROJECT_ID,
        user_id=uuid4(),
        role_in_project=ProjectMemberRole.GROUP_LEAD,
    )
    source_member = ProjectMember(
        project_id=PROJECT_ID,
        user_id=uuid4(),
        role_in_project=ProjectMemberRole.GROUP_LEAD,
    )
    gip_member = ProjectMember(
        project_id=PROJECT_ID,
        user_id=uuid4(),
        role_in_project=ProjectMemberRole.GIP,
    )
    service, repo = _service(
        [task],
        members=[target_member, source_member, gip_member],
        member_codes={
            target_member.id: ["КР"],
            source_member.id: ["АР"],
            gip_member.id: [],
        },
    )

    view = await service.get_task_roles(task.id)

    assert repo.replace_calls == 0  # предложение не сохраняется
    by_role = {proposal.role: proposal for proposal in view.suggestions}
    assert by_role[RaciRole.ACCOUNTABLE].user_id == target_member.user_id
    assert by_role[RaciRole.CONSULTED].user_id == source_member.user_id
    assert by_role[RaciRole.INFORMED].user_id == gip_member.user_id
    assert all(proposal.reason for proposal in view.suggestions)


@pytest.mark.asyncio
async def test_suggestion_without_members_is_empty():
    """Нет участников проекта — нет предложения (DOMAIN §4.4.1: не выдумываем)."""
    task = _task()
    service, _repo = _service([task])
    view = await service.get_task_roles(task.id)
    assert view.suggestions == []
    assert view.assignments == []
