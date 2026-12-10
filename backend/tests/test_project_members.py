"""Членство в проекте (R1.2): ограничения БД, каскады, backfill-инвариант.

Тесты работают на живой БД (`gip_assistant`, данные тестовые), как и остальные
интеграционные тесты проекта (`test_revoked_token_repo.py`): каждая строка
создаётся с уникальным `uuid` и удаляется в teardown.

Вторая половина файла — гейт П-1 «двойная запись владельца» (аудит
R1.1–R1.3, находка M-1): создание проекта и смена владельца пишут и
`owner_user_id`, и членство `project_members(role_in_project='gip')`.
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
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project import ProjectNotFoundError
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import ProjectMemberRole

#: Инвариант П-1: у проекта с непустым владельцем есть членство **этого же**
#: пользователя с ролью `gip`. Обратное неверно: членство без владельца
#: допустимо (владелец — deprecated колонка), поэтому проверяется только
#: пропуск владельца.
_OWNER_INVARIANT_SQL = (
    "SELECT count(*) FROM projects p "
    "WHERE p.owner_user_id IS NOT NULL AND NOT EXISTS ("
    "  SELECT 1 FROM project_members m "
    "  WHERE m.project_id = p.id AND m.user_id = p.owner_user_id "
    "    AND m.role_in_project = 'gip'"
    ")"
)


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


# ---------- Гейт П-1: двойная запись владельца ----------


@pytest.fixture
async def gate_ctx() -> dict[str, list[UUID]]:
    """Пользователи и проекты гейта П-1; уборка (с каскадами) — в teardown."""
    ctx: dict[str, list[UUID]] = {"user_ids": [], "project_ids": []}
    yield ctx

    async with AsyncSessionLocal() as session:
        if ctx["project_ids"]:
            await session.execute(
                delete(ProjectMemberModel).where(
                    ProjectMemberModel.project_id.in_(ctx["project_ids"])
                )
            )
            await session.execute(
                delete(ProjectModel).where(ProjectModel.id.in_(ctx["project_ids"]))
            )
        if ctx["user_ids"]:
            await session.execute(
                delete(ProjectMemberModel).where(
                    ProjectMemberModel.user_id.in_(ctx["user_ids"])
                )
            )
            await session.execute(
                delete(UserModel).where(UserModel.id.in_(ctx["user_ids"]))
            )
        await session.commit()


async def _make_user(ctx: dict[str, list[UUID]]) -> UUID:
    """Создать пользователя-владельца и запомнить его для teardown."""
    async with AsyncSessionLocal() as session:
        user = _user()
        session.add(user)
        await session.flush()
        user_id = user.id
        await session.commit()
    ctx["user_ids"].append(user_id)
    return user_id


def _service(session) -> ProjectService:
    return ProjectService(
        project_repo=SqlAlchemyProjectRepository(session),
        member_repo=SqlAlchemyProjectMemberRepository(session),
    )


async def _owner_invariant_violations() -> int:
    async with AsyncSessionLocal() as session:
        return int(await session.scalar(text(_OWNER_INVARIANT_SQL)) or 0)


async def test_create_project_writes_owner_and_gip_membership(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Создание проекта пишет и владельца, и членство `gip` (П-1)."""
    owner_id = await _make_user(gate_ctx)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        project = await service.create_project(
            name="Проект П-1", code=f"P1-{uuid4()}", owner_user_id=owner_id
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

        assert project.owner_user_id == owner_id

    async with AsyncSessionLocal() as session:
        member = await SqlAlchemyProjectMemberRepository(
            session
        ).get_by_project_and_user(project.id, owner_id)

    assert member is not None, "владелец без членства — нарушение П-1"
    assert member.role_in_project is ProjectMemberRole.GIP


async def test_create_project_membership_is_idempotent(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Повторная обработка не создаёт дубль и не падает на UNIQUE (П-1)."""
    owner_id = await _make_user(gate_ctx)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        project = await service.create_project(
            name="Проект П-1 идемпотентный",
            code=f"P1I-{uuid4()}",
            owner_user_id=owner_id,
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

    # Повторные вызовы того же пути: смена владельца на того же пользователя
    # и прямой upsert членства — ни один не должен создать вторую строку.
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.change_owner(project.id, owner_id)
        await service.change_owner(project.id, owner_id)
        await SqlAlchemyProjectMemberRepository(session).upsert(
            ProjectMember(
                project_id=project.id,
                user_id=owner_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        )
        await session.commit()

    async with AsyncSessionLocal() as session:
        total = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(ProjectMemberModel.project_id == project.id)
        )
    assert total == 1

    # И членство, идемпотентно переписанное дважды, — по-прежнему `gip`.
    async with AsyncSessionLocal() as session:
        member = await SqlAlchemyProjectMemberRepository(
            session
        ).get_by_project_and_user(project.id, owner_id)
    assert member is not None
    assert member.role_in_project is ProjectMemberRole.GIP


async def test_upsert_membership_rejects_nothing_on_repeat(
    members_ctx: tuple[UUID, UUID],
) -> None:
    """`upsert` идемпотентен на уровне репозитория: роль приводится, дубля нет."""
    user_id, project_id = members_ctx
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        first = await repo.upsert(
            ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.OBSERVER,
            )
        )
        second = await repo.upsert(
            ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        )
        await session.commit()

        assert first.id == second.id, "upsert обязан обновлять строку, не вставлять"
        assert second.role_in_project is ProjectMemberRole.GIP
        assert len(await repo.get_by_project(project_id)) == 1


async def test_create_project_without_owner_creates_no_membership(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Легаси-путь: проект без владельца членства не получает — это норма.

    Ровно так выглядят 25 существующих проектов БД (`owner_user_id IS NULL`):
    правило П-1 их не касается, членства у них нет и не требуется.
    """
    async with AsyncSessionLocal() as session:
        service = _service(session)
        project = await service.create_project(
            name="Проект без владельца", code=f"P1N-{uuid4()}"
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

        assert project.owner_user_id is None

    async with AsyncSessionLocal() as session:
        total = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(ProjectMemberModel.project_id == project.id)
        )
    assert total == 0


async def test_owner_membership_invariant_holds() -> None:
    """Инвариант П-1 на всей БД: владелец ⇒ членство `gip` этого пользователя.

    Заменяет разовый backfill M2: инвариант проверяется на любом состоянии
    БД, поэтому штатное создание проекта больше не может его нарушить.
    Проекты без владельца (25 легаси-проектов) инвариантом не покрываются —
    им членство не нужно.
    """
    assert await _owner_invariant_violations() == 0


async def test_change_owner_demotes_previous_gip(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Смена владельца: прежний `gip` понижается, новый получает `gip`.

    Частичный `uq_project_members_one_gip` запрещает две строки `gip` на
    проект, поэтому порядок «понизить прежнего → выдать новому» обязателен:
    выбор поведения зафиксирован здесь (понижение `gip` → `observer`, а не
    удаление членства).
    """
    first_owner = await _make_user(gate_ctx)
    second_owner = await _make_user(gate_ctx)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        project = await service.create_project(
            name="Проект смены владельца",
            code=f"P1C-{uuid4()}",
            owner_user_id=first_owner,
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        updated = await service.change_owner(project.id, second_owner)
        await session.commit()

        assert updated.owner_user_id == second_owner

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        previous = await repo.get_by_project_and_user(project.id, first_owner)
        current = await repo.get_by_project_and_user(project.id, second_owner)
        gip_count = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(
                ProjectMemberModel.project_id == project.id,
                ProjectMemberModel.role_in_project == "gip",
            )
        )

    assert previous is not None, "членство прежнего владельца обязано сохраниться"
    assert previous.role_in_project is ProjectMemberRole.OBSERVER
    assert current is not None
    assert current.role_in_project is ProjectMemberRole.GIP
    assert gip_count == 1
    assert await _owner_invariant_violations() == 0


async def test_change_owner_to_none_demotes_and_clears(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Снятие владельца: `owner_user_id = NULL`, прежний `gip` → `observer`."""
    owner_id = await _make_user(gate_ctx)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        project = await service.create_project(
            name="Проект без владельца после смены",
            code=f"P1Z-{uuid4()}",
            owner_user_id=owner_id,
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        updated = await service.change_owner(project.id, None)
        await session.commit()
        assert updated.owner_user_id is None

    async with AsyncSessionLocal() as session:
        member = await SqlAlchemyProjectMemberRepository(
            session
        ).get_by_project_and_user(project.id, owner_id)
    assert member is not None
    assert member.role_in_project is ProjectMemberRole.OBSERVER


async def test_change_owner_unknown_project_raises(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Смена владельца несуществующего проекта — `ProjectNotFoundError`."""
    owner_id = await _make_user(gate_ctx)
    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectNotFoundError):
            await _service(session).change_owner(uuid4(), owner_id)
