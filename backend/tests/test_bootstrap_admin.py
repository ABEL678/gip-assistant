"""Тесты backend.scripts.bootstrap_admin (шаг 6.1)."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from backend.scripts.bootstrap_admin import bootstrap_admin
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import UserRole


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
    project_repo = AsyncMock()
    project_repo.get_all.return_value = projects
    project_repo.save.side_effect = lambda p: p

    result = await bootstrap_admin(
        user_repo,
        project_repo,
        "owner@example.com",
        role_gip=True,
        assign_legacy_projects=True,
    )

    assert result.promoted is True
    assert result.role == "GIP"
    # Пакет R1.1: привилегия — роль ADMIN; флаг is_admin скриптом не меняется.
    assert user.is_admin is False
    assert user.role is UserRole.GIP
    assert result.assigned_projects == 1
    assert projects[0].owner_user_id == user.id
    assert projects[1].owner_user_id is not None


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
        user_repo, project_repo, "owner@example.com", assign_legacy_projects=True
    )

    assert result.promoted is False
    assert result.assigned_projects == 0


@pytest.mark.asyncio
async def test_bootstrap_unknown_user_raises() -> None:
    user_repo = AsyncMock()
    user_repo.get_by_email.return_value = None
    with pytest.raises(ValueError, match="не найден"):
        await bootstrap_admin(user_repo, AsyncMock(), "none@example.com")
