"""Тесты backend.scripts.bootstrap_admin (шаг 6.1, правило П-1).

Назначение владельца идёт через `ProjectService.change_owner`, поэтому тесты
проверяют не только колонку `owner_user_id`, но и запись членства
`project_members(role_in_project='gip')` — без неё проекты бэкфилла остались бы
без ГИПа и после R3.1 стали бы недоступны самому владельцу.
"""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.scripts.bootstrap_admin import bootstrap_admin
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole


def _project_repo(projects: list[Project]) -> AsyncMock:
    """Репозиторий проектов: `get_by_id` находит объекты из списка."""
    repo = AsyncMock()
    repo.get_all.return_value = projects
    repo.save.side_effect = lambda p: p

    async def _get_by_id(project_id):
        return next((p for p in projects if p.id == project_id), None)

    repo.get_by_id.side_effect = _get_by_id
    return repo


def _member_repo() -> AsyncMock:
    member_repo = AsyncMock()
    member_repo.get_by_project_and_user.return_value = None
    member_repo.upsert.side_effect = lambda m: m
    return member_repo


@pytest.mark.asyncio
async def test_bootstrap_promotes_and_assigns_legacy_projects() -> None:
    user = User(id=uuid4(), name="Owner", email="owner@example.com")
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = user
    user_repo.save.side_effect = lambda u: u

    projects = [
        Project(name="A", code="A"),
        Project(name="B", code="B", owner_user_id=uuid4()),
    ]
    project_repo = _project_repo(projects)
    member_repo = _member_repo()

    result = await bootstrap_admin(
        user_repo,
        project_repo,
        "owner@example.com",
        member_repo=member_repo,
        role_gip=True,
        assign_legacy_projects=True,
    )

    assert result.promoted is True
    assert result.role == "GIP"
    # --role GIP выдаёт роль ГИПа: админских прав (они определяются ролью
    # ADMIN, R2.x) такой пользователь не получает; легаси-флаг не трогается.
    assert user.is_admin is False
    assert user.role is UserRole.GIP
    assert result.assigned_projects == 1
    assert projects[0].owner_user_id == user.id
    assert projects[1].owner_user_id is not None

    # П-1: назначенный владелец получил и членство `gip`; проект с владельцем
    # не переназначался, поэтому членство записано ровно один раз.
    member_repo.upsert.assert_awaited_once()
    member = member_repo.upsert.await_args.args[0]
    assert isinstance(member, ProjectMember)
    assert member.project_id == projects[0].id
    assert member.user_id == user.id
    assert member.role_in_project is ProjectMemberRole.GIP


@pytest.mark.asyncio
async def test_bootstrap_assign_requires_member_repo() -> None:
    """Без репозитория членства назначение владельцев запрещено (П-1).

    Молчаливый пропуск записи членства запрещён: это воспроизвело бы дефект
    M-1 («двойная запись владельца» не реализована) на пути бэкфилла.
    """
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = User(
        id=uuid4(), name="Owner", email="owner@example.com"
    )

    with pytest.raises(ValueError, match="П-1"):
        await bootstrap_admin(
            user_repo,
            _project_repo([]),
            "owner@example.com",
            assign_legacy_projects=True,
        )


@pytest.mark.asyncio
async def test_bootstrap_sets_admin_role_without_flag_shim() -> None:
    """Шим B-1 снят (R2.x): администратор получает роль и не нуждается в флаге."""
    user = User(id=uuid4(), name="Owner", email="owner@example.com")
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = user
    user_repo.save.side_effect = lambda u: u
    project_repo = AsyncMock()
    project_repo.get_all.return_value = []

    result = await bootstrap_admin(user_repo, project_repo, "owner@example.com")

    assert result.role == "ADMIN"
    assert user.role is UserRole.ADMIN
    # Легаси-флаг больше не выставляется: проверки прав читают роль, поэтому
    # скрипт не поддерживает второй носитель привилегии.
    assert user.is_admin is False


@pytest.mark.asyncio
async def test_bootstrap_is_idempotent() -> None:
    user = User(
        id=uuid4(),
        name="Owner",
        email="owner@example.com",
        role=UserRole.ADMIN,
    )
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = user
    user_repo.save.side_effect = lambda u: u
    project_repo = AsyncMock()
    project_repo.get_all.return_value = []

    result = await bootstrap_admin(
        user_repo,
        project_repo,
        "owner@example.com",
        member_repo=_member_repo(),
        assign_legacy_projects=True,
    )

    assert result.promoted is False
    assert result.assigned_projects == 0
    # Роль уже целевая — повторный запуск ничего не меняет (и флаг не трогает:
    # его больше нет в модели привилегий).
    assert user.is_admin is False

    again = await bootstrap_admin(
        user_repo,
        project_repo,
        "owner@example.com",
        member_repo=_member_repo(),
        assign_legacy_projects=True,
    )

    assert again.promoted is False
    assert user.role is UserRole.ADMIN
    assert user.is_admin is False


@pytest.mark.asyncio
async def test_bootstrap_unknown_user_raises() -> None:
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = None
    with pytest.raises(ValueError, match="не найден"):
        await bootstrap_admin(user_repo, AsyncMock(), "none@example.com")
