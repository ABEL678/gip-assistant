"""Изоляция RFI по членству в проекте (B1 приёмочного аудита 6.1 → R2.3).

`/api/rfis/{rfi_id}` — четыре операции, изоляция обеспечивается реальным
`enforce_ownership` (в отличие от auth_test_utils, здесь guard НЕ глушится).
Подменяются только `get_current_user`, репозитории и сервис RFI.

Переезд R2.3: доступ решает **членство** в `project_members`, а не
`projects.owner_user_id`; отказ — 404 с телом `NOT_FOUND_DETAIL`, как у
несуществующего RFI (существование чужого объекта по ответу не определяется).
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.task import Task
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ProjectMemberRole,
    RfiState,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG

# Роль участника в этом файле — ГИП, и это осознанно: предмет проверки здесь —
# изоляция проекта, а не ролевая матрица. Порядок зависимостей —
# `[*AUTH_GUARDED, *ROLE_GUARD]` (`access.py`): сначала JWT, затем
# `enforce_ownership` (изоляция), и только после неё ролевой гейт. С ролью
# OBSERVER `PATCH`/`DELETE` и `POST /escalate` **своего** проекта получали бы
# 403 от ролевого гейта, и парный тест «свой проект разрешён» ловил бы отказ по
# роли, а не проверку изоляции.
ACTOR_ROLE = UserRole.GIP

# (метод, суффикс пути, JSON-тело) — четыре операции над RFI.
RFI_OPERATIONS = [
    ("GET", "", None),
    ("PATCH", "", {}),
    ("DELETE", "", None),
    ("POST", "/escalate", None),
]


def _project(owner_id):
    return Project(
        id=uuid4(),
        name="P",
        code="P",
        owner_user_id=owner_id,
        organization_id=DEFAULT_ORG,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _rfi(project_id, *, is_rfi=True):
    return Task(
        id=uuid4(),
        project_id=project_id,
        title="RFI без ответа",
        is_rfi=is_rfi,
        rfi_state=RfiState.OPEN if is_rfi else None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _membership(project_id, user_id):
    return ProjectMember(
        project_id=project_id,
        user_id=user_id,
        role_in_project=ProjectMemberRole.GIP,
    )


async def _empty_session():
    yield None


def _app(user, *, project, rfi, membership=None):
    """Приложение с реальным guard'ом и моками репозиториев/сервиса."""
    app = FastAPI()
    app.include_router(routes_ns.rfis_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[deps.get_db_session] = _empty_session
    # task_repo читает и guard (ветка rfi_id), и сервис RFI.
    app.dependency_overrides[deps.get_task_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=rfi)
    )
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(return_value=project)
    )
    # Членство — единственное основание доступа (R2.3); None — «нет членства».
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )
    service = AsyncMock()
    service.get.return_value = rfi
    service.update.return_value = rfi
    service.delete.return_value = None
    service.escalate.return_value = rfi
    service.escalate_manual.return_value = rfi
    app.dependency_overrides[deps.get_rfi_service] = lambda: service
    return app


async def _request(app, method, path, body=None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


@pytest.mark.parametrize("method,suffix,body", RFI_OPERATIONS)
async def test_foreign_project_rfi_404(method, suffix, body):
    """Нет членства — RFI чужого проекта не виден и не меняется: 404."""
    member = User(
        id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    project = _project(uuid4())  # владелец в колонке — другой пользователь
    rfi = _rfi(project.id)
    app = _app(member, project=project, rfi=rfi)

    response = await _request(app, method, f"/api/rfis/{rfi.id}{suffix}", body)

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.parametrize(
    "method,suffix,body,expected",
    [
        ("GET", "", None, 200),
        ("PATCH", "", {}, 200),
        ("DELETE", "", None, 204),
        ("POST", "/escalate", None, 200),
    ],
)
async def test_member_project_rfi_allowed(method, suffix, body, expected):
    """Участник проекта проходит те же четыре операции (основание — членство)."""
    owner = User(
        id=uuid4(), name="owner", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    project = _project(owner.id)
    rfi = _rfi(project.id)
    app = _app(
        owner,
        project=project,
        rfi=rfi,
        membership=_membership(project.id, owner.id),
    )

    response = await _request(app, method, f"/api/rfis/{rfi.id}{suffix}", body)

    assert response.status_code == expected, response.text
    if expected != 204:
        assert response.json()["id"] == str(rfi.id)


@pytest.mark.parametrize("method,suffix,body", RFI_OPERATIONS)
async def test_missing_rfi_404(method, suffix, body):
    """Нет такого RFI — 404 от guard'а, а не fail-open."""
    member = User(
        id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    app = _app(member, project=_project(uuid4()), rfi=None)

    response = await _request(app, method, f"/api/rfis/{uuid4()}{suffix}", body)

    assert response.status_code == 404, response.text


async def test_non_rfi_task_id_404():
    """ID обычной задачи (is_rfi=false) не открывает RFI-роут."""
    member = User(
        id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
    )
    project = _project(member.id)
    task = _rfi(project.id, is_rfi=False)
    app = _app(
        member,
        project=project,
        rfi=task,
        membership=_membership(project.id, member.id),
    )

    response = await _request(app, "GET", f"/api/rfis/{task.id}")

    assert response.status_code == 404, response.text


async def test_admin_sees_foreign_rfi():
    """Admin видит RFI чужого проекта и без членства (исключение в политике)."""
    admin = User(id=uuid4(), name="admin", role=UserRole.ADMIN)
    project = _project(uuid4())
    rfi = _rfi(project.id)
    app = _app(admin, project=project, rfi=rfi)

    response = await _request(app, "GET", f"/api/rfis/{rfi.id}")

    assert response.status_code == 200, response.text
