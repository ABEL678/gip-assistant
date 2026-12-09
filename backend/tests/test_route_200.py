"""По одному GET на каждый из 20 роутеров с валидным токеном (6.1)."""

from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.tests.auth_test_utils import apply_auth_overrides

CASES = [
    ("actions", "/api/projects/{id}/actions", deps.get_action_service, "list_by_project"),
    ("decision_links", "/api/projects/{id}/decision-links", deps.get_decision_link_service, "list_by_project"),
    ("decision_norms", "/api/decisions/{id}/norms", deps.get_decision_norm_service, "list_norms_by_decision"),
    ("decisions", "/api/projects/{id}/decisions", deps.get_decision_service, "list_by_project"),
    ("document_links", "/api/documents/{id}/links", deps.get_document_link_service, "list_by_source"),
    ("document_types", "/api/document-types", deps.get_document_type_service, "list_all"),
    ("document_versions", "/api/documents/{id}/versions", deps.get_document_version_service, "list_by_document"),
    ("documents", "/api/projects/{id}/documents", deps.get_document_service, "list_by_project"),
    ("entity_types", "/api/projects/{id}/entity-types", deps.get_entity_type_service, "list_by_project"),
    ("goals", "/api/projects/{id}/goals", deps.get_goal_service, "list_by_project"),
    ("import_excel", "/api/projects/{id}/import-logs", deps.get_import_log_repo, "get_by_project"),
    ("matrix", "/api/projects/{id}/matrix", deps.get_cross_task_repo, "get_by_project"),
    ("norms", "/api/projects/{id}/norms", deps.get_norm_service, "list_by_project"),
    ("premises", "/api/projects/{id}/premises", deps.get_premise_service, "list_by_project"),
    ("project_standards", "/api/premises/{id}/standards", deps.get_project_standard_service, "list_by_premise"),
    ("projects", "/api/projects", deps.get_project_repo, "get_all"),
    ("results", "/api/projects/{id}/results", deps.get_result_service, "list_by_project"),
    ("revisions", "/api/documents/{id}/revisions", deps.get_revision_service, "list_by_document"),
    ("rfis", "/api/projects/{id}/rfis", deps.get_rfi_service, "list_by_project"),
    ("tasks", "/api/projects/{id}/tasks", deps.get_task_repo, "get_by_project"),
]


@pytest.mark.parametrize("name,path,getter,method", CASES)
@pytest.mark.asyncio
async def test_router_200_with_token(name, path, getter, method):
    mock = AsyncMock()
    setattr(mock, method, AsyncMock(return_value=[]))
    app = FastAPI()
    app.include_router(getattr(routes_ns, f"{name}_router"))
    apply_auth_overrides(app)
    app.dependency_overrides[getter] = lambda: mock

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(path.format(id=uuid4()))

    assert response.status_code == 200, (name, response.text)
