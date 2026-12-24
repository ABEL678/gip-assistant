"""Cross-project ссылки: чужой ref → ValueError (шаг 6.1, аудит).

Модуль про **бизнес-правило домена**, а не про изоляцию доступа. Семь кейсов
из восьми — сервисные: приложение не строится вовсе, поэтому заглушка гварда
(`apply_auth_overrides`) к ним не относилась и ничего не глушила (долг №1,
инвентаризация 05.07.2026: «7 из 8 — фиктивные для изоляции»). Заглушка снята.

Восьмой кейс — HTTP-уровень (`POST /api/projects/{project_id}/goals`):
приложение собирается с **живым** `enforce_ownership`, актор — ГИП-участник
проекта, подменены только актор, сессия и два репозитория, которые читает
гвард. Проверяется доменное правило (чужой `premise_id` → 400), изоляция
здесь **не заявляется** — она живёт в `test_goals_routes.py` и
`test_ownership_routes.py`.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.services.action_service import ActionService
from backend.src.domain.services.document_service import DocumentService
from backend.src.domain.services.goal_service import GoalService
from backend.src.domain.services.norm_service import NormService
from backend.src.domain.services.project_standard_service import (
    ProjectStandardService,
)
from backend.src.domain.value_objects.enums import (
    NormType,
    ProjectMemberRole,
    UserRole,
)

OWN = uuid4()
FOREIGN = uuid4()

#: Роль актора в HTTP-кейсе — ГИП: с ролью ниже ГИП запрос отверг бы ролевой
#: гейт (403) и до доменного правила 400 дело бы не дошло.
ACTOR_ROLE = UserRole.GIP


async def test_goal_foreign_premise_rejected() -> None:
    repo = AsyncMock()
    premise_repo = AsyncMock()
    premise_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = GoalService(repo=repo, premise_repo=premise_repo)
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(project_id=OWN, formulation="Цель", premise_ids=[uuid4()])


async def _empty_session():
    """Сессия-заглушка: гварду и сервису-заглушке БД в этом кейсе не нужна."""
    yield None


#: Организация актора и проекта (G-B07: NULL → отказ, кейс проверяет 400 домена).
_ORG = uuid4()


def _project(project_id) -> Project:
    return Project(
        id=project_id,
        name="P",
        code="P",
        owner_user_id=uuid4(),
        organization_id=_ORG,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


def _goal_route_app(service) -> FastAPI:
    """Роутер целей с живым гвардом: подменены актор, сессия и репозитории."""

    async def _get_project(project_id):
        return _project(project_id)

    async def _get_membership(project_id, user_id):
        return ProjectMember(
            project_id=project_id,
            user_id=user_id,
            role_in_project=ProjectMemberRole.GIP,
        )

    app = FastAPI()
    app.include_router(routes_ns.goals_router)
    app.dependency_overrides[get_current_user] = lambda: User(
        id=uuid4(), name="gip", role=ACTOR_ROLE, organization_id=_ORG
    )
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = lambda: AsyncMock(
        get_by_id=AsyncMock(side_effect=_get_project)
    )
    app.dependency_overrides[deps.get_project_member_repo] = lambda: AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_membership)
    )
    app.dependency_overrides[deps.get_goal_service] = lambda: service
    return app


async def test_goal_foreign_premise_route_400() -> None:
    """Доменное правило на HTTP-уровне: чужой `premise_id` → 400, не 404/403.

    Изоляции этот кейс не доказывает и не заявляет (гвард пропускает
    участника проекта); предмет — маппинг `ValueError` домена в 400.
    """
    repo = AsyncMock()
    premise_repo = AsyncMock()
    premise_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = GoalService(repo=repo, premise_repo=premise_repo)
    app = _goal_route_app(service)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/projects/{OWN}/goals",
            json={"formulation": "Цель", "premise_ids": [str(uuid4())]},
        )
    assert response.status_code == 400
    assert "другому проекту" in response.json()["detail"]


async def test_document_foreign_entity_rejected() -> None:
    repo = AsyncMock()
    type_repo = AsyncMock()
    type_repo.get_by_id.return_value = object()
    task_repo = AsyncMock()
    entity_repo = AsyncMock()
    entity_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = DocumentService(
        repo=repo,
        document_type_repo=type_repo,
        task_repo=task_repo,
        entity_repo=entity_repo,
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=OWN,
            document_type_id=uuid4(),
            document_name="Док",
            cipher="Д",
            entity_id=uuid4(),
        )


async def test_document_foreign_task_rejected() -> None:
    repo = AsyncMock()
    type_repo = AsyncMock()
    type_repo.get_by_id.return_value = object()
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = DocumentService(
        repo=repo, document_type_repo=type_repo, task_repo=task_repo
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=OWN,
            document_type_id=uuid4(),
            document_name="Док",
            cipher="Д",
            task_id=uuid4(),
        )


async def test_document_foreign_parent_rejected() -> None:
    repo = AsyncMock()
    repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    type_repo = AsyncMock()
    type_repo.get_by_id.return_value = object()
    service = DocumentService(
        repo=repo, document_type_repo=type_repo, task_repo=AsyncMock()
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=OWN,
            document_type_id=uuid4(),
            document_name="Док",
            cipher="Д",
            version_parent_id=uuid4(),
        )


async def test_action_foreign_task_rejected() -> None:
    repo = AsyncMock()
    task_repo = AsyncMock()
    task_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = ActionService(repo=repo, task_repo=task_repo)
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=OWN, formulation="Действие", task_id=uuid4()
        )


async def test_norm_foreign_document_rejected() -> None:
    repo = AsyncMock()
    repo.get_by_code.return_value = None
    document_repo = AsyncMock()
    document_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = NormService(repo=repo, document_repo=document_repo)
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(
            project_id=OWN,
            code="СП",
            title="Норма",
            norm_type=NormType.GOST,
            document_id=uuid4(),
        )


async def test_standard_foreign_premise_update_rejected() -> None:
    repo = AsyncMock()
    repo.get_by_id.return_value = SimpleNamespace(premise_id=uuid4())
    premise_repo = AsyncMock()
    premise_repo.get_by_id.side_effect = [
        SimpleNamespace(project_id=OWN),
        SimpleNamespace(project_id=FOREIGN),
    ]
    service = ProjectStandardService(
        repo=repo, premise_repo=premise_repo
    )
    with pytest.raises(ValueError, match="другому проекту"):
        await service.update(uuid4(), premise_id=uuid4())
