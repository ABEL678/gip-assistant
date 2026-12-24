"""G-B07: SQL-выборки с организацией на отдельной тестовой БД (`test_*`).

`SqlAlchemyProjectRepository`: `get_by_member` фильтрует организацию (JOIN
users: организация пользователя задана и совпадает с организацией проекта;
NULL и чужая организация не возвращаются); `get_by_organization(None)` → [];
`get_organization_id` читает организацию без декодирования стадии.
`SqlAlchemyAgentLogRepository.list_recent(organization_id=…)`: «глобальный»
журнал агента для не-администратора сужается до проектов своей организации.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete

from backend.src.adapters.db.models.agent_log import AgentLogModel
from backend.src.adapters.db.models.organization import (
    Organization as OrganizationModel,
)
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.agent_log_repository import (
    SqlAlchemyAgentLogRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal

# =========== 4. SQL: выборка с организацией (тестовая БД) ===========


@pytest.fixture
async def org_rows():
    org_a = OrganizationModel(name=f"GB07-A-{uuid4()}")
    org_b = OrganizationModel(name=f"GB07-B-{uuid4()}")
    async with AsyncSessionLocal() as session:
        session.add_all([org_a, org_b])
        await session.flush()
        user_a = UserModel(
            name="u-a", email=f"gb07-a-{uuid4()}@example.com", role="GIP",
            organization_id=org_a.id,
        )
        user_b = UserModel(
            name="u-b", email=f"gb07-b-{uuid4()}@example.com", role="GIP",
            organization_id=org_b.id,
        )
        user_null = UserModel(
            name="u-null", email=f"gb07-n-{uuid4()}@example.com", role="GIP",
            organization_id=None,
        )
        session.add_all([user_a, user_b, user_null])
        await session.flush()
        p_a1 = ProjectModel(
            name="p-a1", code=f"GB07-A1-{uuid4()}", organization_id=org_a.id
        )
        p_a2 = ProjectModel(
            name="p-a2", code=f"GB07-A2-{uuid4()}", organization_id=org_a.id
        )
        p_b = ProjectModel(
            name="p-b", code=f"GB07-B-{uuid4()}", organization_id=org_b.id
        )
        p_null = ProjectModel(name="p-null", code=f"GB07-N-{uuid4()}")
        session.add_all([p_a1, p_a2, p_b, p_null])
        await session.flush()
        session.add_all(
            [
                # законное членство пользователя org A
                ProjectMemberModel(
                    project_id=p_a1.id, user_id=user_a.id, role_in_project="gip"
                ),
                # членство в чужой организации (не должно давать доступ)
                ProjectMemberModel(
                    project_id=p_b.id, user_id=user_a.id, role_in_project="gip"
                ),
                # NULL-организация пользователя: членство есть, доступа нет
                ProjectMemberModel(
                    project_id=p_null.id, user_id=user_null.id,
                    role_in_project="gip",
                ),
                ProjectMemberModel(
                    project_id=p_a1.id, user_id=user_null.id,
                    role_in_project="observer",
                ),
                # законное членство пользователя org B
                ProjectMemberModel(
                    project_id=p_b.id, user_id=user_b.id, role_in_project="observer"
                ),
            ]
        )
        log_a1 = AgentLogModel(
            agent_name="rfi_agent", project_id=p_a1.id,
            action="run", result="success",
        )
        log_b = AgentLogModel(
            agent_name="rfi_agent", project_id=p_b.id,
            action="run", result="success",
        )
        log_null_project = AgentLogModel(
            agent_name="rfi_agent", project_id=p_null.id,
            action="run", result="success",
        )
        log_no_project = AgentLogModel(
            agent_name="rfi_agent", project_id=None,
            action="run", result="success",
        )
        session.add_all([log_a1, log_b, log_null_project, log_no_project])
        await session.commit()
        ids = SimpleNamespace(
            org_a=org_a.id, org_b=org_b.id,
            user_a=user_a.id, user_b=user_b.id, user_null=user_null.id,
            p_a1=p_a1.id, p_a2=p_a2.id, p_b=p_b.id, p_null=p_null.id,
            log_a1=log_a1.id, log_b=log_b.id,
            log_null_project=log_null_project.id,
            log_no_project=log_no_project.id,
        )

    yield ids

    async with AsyncSessionLocal() as session:
        project_ids = [ids.p_a1, ids.p_a2, ids.p_b, ids.p_null]
        user_ids = [ids.user_a, ids.user_b, ids.user_null]
        log_ids = [
            ids.log_a1, ids.log_b, ids.log_null_project, ids.log_no_project
        ]
        await session.execute(
            delete(AgentLogModel).where(AgentLogModel.id.in_(log_ids))
        )
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id.in_(project_ids)
            )
        )
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.user_id.in_(user_ids)
            )
        )
        await session.execute(
            delete(ProjectModel).where(ProjectModel.id.in_(project_ids))
        )
        await session.execute(delete(UserModel).where(UserModel.id.in_(user_ids)))
        await session.execute(
            delete(OrganizationModel).where(
                OrganizationModel.id.in_([ids.org_a, ids.org_b])
            )
        )
        await session.commit()


async def test_repository_get_by_member_filters_organization(org_rows):
    ids = org_rows
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectRepository(session)
        got_a = {p.id for p in await repo.get_by_member(ids.user_a)}
        got_b = {p.id for p in await repo.get_by_member(ids.user_b)}
        got_null = {p.id for p in await repo.get_by_member(ids.user_null)}
    assert got_a == {ids.p_a1}
    assert ids.p_b not in got_a
    assert ids.p_null not in got_a
    assert got_b == {ids.p_b}
    assert got_null == set()


async def test_repository_get_by_organization(org_rows):
    ids = org_rows
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectRepository(session)
        got_a = {p.id for p in await repo.get_by_organization(ids.org_a)}
        got_b = {p.id for p in await repo.get_by_organization(ids.org_b)}
        got_none = await repo.get_by_organization(None)
    assert got_a == {ids.p_a1, ids.p_a2}
    assert got_b == {ids.p_b}
    assert got_none == []


async def test_repository_get_organization_id_without_stage(org_rows):
    ids = org_rows
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectRepository(session)
        assert await repo.get_organization_id(ids.p_a1) == ids.org_a
        assert await repo.get_organization_id(ids.p_b) == ids.org_b
        assert await repo.get_organization_id(ids.p_null) is None
        assert await repo.get_organization_id(uuid4()) is None


async def test_agent_log_global_query_scoped_by_organization(org_rows):
    """«Глобальный» журнал агента для не-администратора — только своя org."""
    ids = org_rows
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyAgentLogRepository(session)
        got = {
            e.id
            for e in await repo.list_recent(
                organization_id=ids.org_a, limit=200
            )
        }
        got_all = {e.id for e in await repo.list_recent(limit=500)}
    assert ids.log_a1 in got
    assert ids.log_b not in got
    assert ids.log_null_project not in got
    assert ids.log_no_project not in got
    assert ids.log_b in got_all
    assert ids.log_no_project in got_all


