"""Cross-project ссылки: чужой ref → ValueError (шаг 6.1, аудит)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.domain.services.action_service import ActionService
from backend.src.domain.services.document_service import DocumentService
from backend.src.domain.services.goal_service import GoalService
from backend.src.domain.services.norm_service import NormService
from backend.src.domain.services.project_standard_service import (
    ProjectStandardService,
)
from backend.src.domain.value_objects.enums import NormType

OWN = uuid4()
FOREIGN = uuid4()


async def test_goal_foreign_premise_rejected() -> None:
    repo = AsyncMock()
    premise_repo = AsyncMock()
    premise_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = GoalService(repo=repo, premise_repo=premise_repo)
    with pytest.raises(ValueError, match="другому проекту"):
        await service.create(project_id=OWN, formulation="Цель", premise_ids=[uuid4()])


async def test_goal_foreign_premise_route_400() -> None:
    from backend.src.adapters.api import dependencies as deps
    from backend.src.adapters.api import routes as routes_ns
    from backend.tests.auth_test_utils import apply_auth_overrides

    repo = AsyncMock()
    premise_repo = AsyncMock()
    premise_repo.get_by_id.return_value = SimpleNamespace(project_id=FOREIGN)
    service = GoalService(repo=repo, premise_repo=premise_repo)
    app = FastAPI()
    app.include_router(routes_ns.goals_router)
    apply_auth_overrides(app)
    app.dependency_overrides[deps.get_goal_service] = lambda: service
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/projects/{OWN}/goals",
            json={"formulation": "Цель", "premise_ids": [str(uuid4())]},
        )
    assert response.status_code == 400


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
