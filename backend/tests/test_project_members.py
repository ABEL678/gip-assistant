"""Членство в проекте (R1.2): ограничения БД, каскады, backfill-инвариант.

Тесты работают на живой БД (`gip_assistant`, данные тестовые), как и остальные
интеграционные тесты проекта (`test_revoked_token_repo.py`): каждая строка
создаётся с уникальным `uuid` и удаляется в teardown.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.db.models.organization import Organization
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.project_member import (
    ProjectMember as ProjectMemberModel,
)
from backend.src.adapters.db.models.user import User as UserModel
from backend.src.adapters.db.repositories.project_member_repo import (
    SqlAlchemyProjectMemberRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.value_objects.enums import ProjectMemberRole


def _user() -> UserModel:
    return UserModel(
        name="Участник R1.2",
        email=f"r12-member-{uuid4()}@example.com",
        role="OBSERVER",
    )


def _project() -> ProjectModel:
    return ProjectModel(name="Проект R1.2", code=f"R12-{uuid4()}")


@pytest.fixture
async def members_ctx() -> tuple[UUID, UUID]:
    """Пользователь + проект для теста; уборка — в teardown."""
    async with AsyncSessionLocal() as session:
        user, project = _user(), _project()
        session.add_all([user, project])
        await session.flush()
        user_id, project_id = user.id, project.id
        await session.commit()

    yield user_id, project_id

    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(ProjectMemberModel).where(
                ProjectMemberModel.project_id == project_id
            )
        )
        await session.execute(
            delete(ProjectMemberModel).where(ProjectMemberModel.user_id == user_id)
        )
        await session.execute(delete(ProjectModel).where(ProjectModel.id == project_id))
        await session.execute(delete(UserModel).where(UserModel.id == user_id))
        await session.commit()


async def test_unique_project_user(members_ctx: tuple[UUID, UUID]) -> None:
    """`UNIQUE(project_id, user_id)`: повторное членство отвергается БД."""
    user_id, project_id = members_ctx
    async with AsyncSessionLocal() as session:
        session.add(
            ProjectMemberModel(
                project_id=project_id,
                user_id=user_id,
                role_in_project="observer",
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(
                ProjectMemberModel(
                    project_id=project_id,
                    user_id=user_id,
                    role_in_project="group_lead",
                )
            )
            await session.flush()
        await session.rollback()


async def test_one_gip_per_project(members_ctx: tuple[UUID, UUID]) -> None:
    """Частичный `UNIQUE(project_id) WHERE role_in_project='gip'`."""
    user_id, project_id = members_ctx
    second_user = _user()
    async with AsyncSessionLocal() as session:
        session.add(second_user)
        await session.flush()
        second_user_id = second_user.id
        session.add(
            ProjectMemberModel(
                project_id=project_id,
                user_id=user_id,
                role_in_project="gip",
            )
        )
        await session.flush()
        await session.commit()

    try:
        async with AsyncSessionLocal() as session:
            with pytest.raises(IntegrityError):
                session.add(
                    ProjectMemberModel(
                        project_id=project_id,
                        user_id=second_user_id,
                        role_in_project="gip",
                    )
                )
                await session.flush()
            await session.rollback()
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(ProjectMemberModel).where(
                    ProjectMemberModel.user_id == second_user_id
                )
            )
            await session.execute(delete(UserModel).where(UserModel.id == second_user_id))
            await session.commit()


async def test_technical_key_id_project_exists() -> None:
    """Технический `UNIQUE(id, project_id)` — опора составных FK следующих шагов."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = 'project_members'::regclass AND contype = 'u'"
            )
        )
        names = {row[0] for row in result.all()}

    assert {
        "uq_project_members_project_user",
        "uq_project_members_id_project",
    } <= names


async def test_cascade_on_project_delete(members_ctx: tuple[UUID, UUID]) -> None:
    """Удаление проекта каскадом убирает членство."""
    user_id, project_id = members_ctx
    async with AsyncSessionLocal() as session:
        session.add(
            ProjectMemberModel(
                project_id=project_id,
                user_id=user_id,
                role_in_project="observer",
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(delete(ProjectModel).where(ProjectModel.id == project_id))
        await session.commit()

    async with AsyncSessionLocal() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(ProjectMemberModel.project_id == project_id)
        )
    assert left == 0


async def test_cascade_on_user_delete(members_ctx: tuple[UUID, UUID]) -> None:
    """Удаление пользователя каскадом убирает членство."""
    user_id, project_id = members_ctx
    async with AsyncSessionLocal() as session:
        session.add(
            ProjectMemberModel(
                project_id=project_id,
                user_id=user_id,
                role_in_project="observer",
            )
        )
        await session.flush()
        await session.commit()

    async with AsyncSessionLocal() as session:
        await session.execute(delete(UserModel).where(UserModel.id == user_id))
        await session.commit()

    async with AsyncSessionLocal() as session:
        left = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(ProjectMemberModel.user_id == user_id)
        )
    assert left == 0


async def test_backfill_invariant() -> None:
    """Проект с владельцем обязан иметь членство `gip` (backfill M2).

    Обратное неверно: членство без владельца допустимо (владелец — deprecated
    колонка), поэтому проверяется только пропуск владельца.
    """
    async with AsyncSessionLocal() as session:
        orphans = await session.scalar(
            text(
                "SELECT count(*) FROM projects p "
                "WHERE p.owner_user_id IS NOT NULL AND NOT EXISTS ("
                "  SELECT 1 FROM project_members m "
                "  WHERE m.project_id = p.id AND m.role_in_project = 'gip'"
                ")"
            )
        )
    assert orphans == 0


async def test_organization_restrict() -> None:
    """`ON DELETE RESTRICT`: организацию с пользователем удалить нельзя."""
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Организация R1.2 {uuid4()}")
        user = _user()
        session.add_all([org, user])
        await session.flush()
        org_id, user_id = org.id, user.id
        user.organization_id = org_id
        await session.flush()
        await session.commit()

    try:
        async with AsyncSessionLocal() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    delete(Organization).where(Organization.id == org_id)
                )
                await session.flush()
            await session.rollback()
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                UserModel.__table__.update()
                .where(UserModel.id == user_id)
                .values(organization_id=None)
            )
            await session.execute(delete(UserModel).where(UserModel.id == user_id))
            await session.execute(delete(Organization).where(Organization.id == org_id))
            await session.commit()


async def test_repository_roundtrip(members_ctx: tuple[UUID, UUID]) -> None:
    """Репозиторий: создание, чтение по паре, смена роли, удаление."""
    user_id, project_id = members_ctx
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        saved = await repo.save(
            ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        found = await repo.get_by_project_and_user(project_id, user_id)
        assert found is not None
        assert found.id == saved.id
        assert found.role_in_project is ProjectMemberRole.GIP
        assert [m.id for m in await repo.get_by_project(project_id)] == [saved.id]

        found.role_in_project = ProjectMemberRole.OBSERVER
        updated = await repo.save(found)
        await session.commit()
        assert updated.role_in_project is ProjectMemberRole.OBSERVER

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        await repo.delete(updated.id)
        await session.commit()
        assert await repo.get_by_id(updated.id) is None
