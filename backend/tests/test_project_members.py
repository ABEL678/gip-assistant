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
from backend.src.adapters.db.repositories.project_member_section_repo import (
    SqlAlchemyProjectMemberSectionRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.project_section_repo import (
    SqlAlchemyProjectSectionRepository,
)
from backend.src.adapters.db.repositories.user_repo import (
    SqlAlchemyUserRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.domain.entities.project import (
    ProjectNotFoundError,
    ProjectOwnerChangeDeniedError,
    ProjectOwnerInactiveError,
    ProjectOwnerNotFoundError,
    ProjectOwnerOrganizationMismatchError,
    ProjectOwnerRequiredError,
)
from backend.src.domain.entities.project_member import (
    ProjectMember,
    ProjectMemberOrganizationMismatchError,
)
from backend.src.domain.entities.user import User
from backend.src.domain.services.project_member_service import (
    ProjectMemberService,
)
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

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
    """Пользователи, проекты и организация гейта П-1; уборка — в teardown.

    G-B07: add_member/change_owner требуют, чтобы организация цели совпадала
    с организацией проекта (NULL — отказ), поэтому у тестового мира одна
    явно заданная организация.
    """
    ctx: dict[str, list[UUID]] = {"user_ids": [], "project_ids": [], "org_ids": []}
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Организация гейта П-1 {uuid4()}")
        session.add(org)
        await session.flush()
        ctx["org_ids"].append(org.id)
        await session.commit()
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
        if ctx["org_ids"]:
            await session.execute(
                delete(Organization).where(Organization.id.in_(ctx["org_ids"]))
            )
        await session.commit()


async def _make_user(ctx: dict[str, list[UUID]]) -> UUID:
    """Создать пользователя-владельца и запомнить его для teardown."""
    async with AsyncSessionLocal() as session:
        user = _user()
        user.organization_id = ctx["org_ids"][0]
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
        user_repo=SqlAlchemyUserRepository(session),
    )


def _member_service(session) -> ProjectMemberService:
    """Сервис состава проекта на реальных репозиториях тестовой сессии."""
    return ProjectMemberService(
        member_repo=SqlAlchemyProjectMemberRepository(session),
        section_repo=SqlAlchemyProjectSectionRepository(session),
        member_section_repo=SqlAlchemyProjectMemberSectionRepository(session),
        project_repo=SqlAlchemyProjectRepository(session),
        user_repo=SqlAlchemyUserRepository(session),
    )


async def _make_outside_users(
    ctx: dict[str, list[UUID]],
) -> tuple[UUID, UUID, str, str]:
    """Два пользователя вне организации проекта: чужая организация и NULL.

    Возвращает (id чужого, id без организации, email чужого, email без орг.);
    организация и пользователи попадают в teardown `gate_ctx`.
    """
    other_org = Organization(name=f"Чужая организация {uuid4()}")
    foreign, no_org = _user(), _user()
    async with AsyncSessionLocal() as session:
        session.add(other_org)
        await session.flush()
        other_org_id = other_org.id
        foreign.organization_id = other_org_id
        session.add_all([foreign, no_org])
        await session.flush()
        foreign_id, no_org_id = foreign.id, no_org.id
        foreign_email, no_org_email = foreign.email, no_org.email
        await session.commit()
    ctx["org_ids"].append(other_org_id)
    ctx["user_ids"].extend([foreign_id, no_org_id])
    return foreign_id, no_org_id, foreign_email, no_org_email


def _actor(
    user_id: UUID,
    role: UserRole = UserRole.OBSERVER,
    *,
    is_admin: bool = False,
) -> User:
    """Актор операции (доменная сущность: сервис не грузит актора из БД).

    Роль `OBSERVER` по умолчанию — «самый слабый» актор; тесты, где право есть,
    явно передают `ADMIN`/`GIP` или опираются на владение/членство.
    """
    return User(id=user_id, name="Актор", role=role, is_admin=is_admin)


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
            organization_id=gate_ctx["org_ids"][0],
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

    # Повторные вызовы того же пути: смена владельца на того же пользователя
    # и прямой upsert членства — ни один не должен создать вторую строку.
    async with AsyncSessionLocal() as session:
        service = _service(session)
        await service.change_owner(project.id, owner_id, actor=_actor(owner_id))
        await service.change_owner(project.id, owner_id, actor=_actor(owner_id))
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


async def test_create_project_rolls_back_when_membership_write_fails(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Атомарность П-1: исключение при записи членства ⇒ проекта в БД нет (P-5).

    Приёмочный аудит P-5/MAJOR-5: атомарность «проект + членство в одной
    транзакции» держалась только на устройстве `get_db_session`, ни один тест
    не падал, если сервис начнёт глотать ошибку членства. Здесь репозиторий
    членства бросает `RuntimeError`: сервис обязан пробросить исключение, а
    после отката в БД не должно остаться ни проекта, ни членства. Мутация
    «обернуть `_write_owner_membership` в `try/except: pass`» роняет этот тест.
    """
    owner_id = await _make_user(gate_ctx)
    code = f"P1RB-{uuid4()}"

    class _FailingMemberRepo:
        """Обёртка репозитория членства: `upsert` падает (членство не записалось)."""

        def __init__(self, inner) -> None:
            self._inner = inner

        async def upsert(self, member):  # noqa: ANN001, ANN201
            raise RuntimeError("запись членства упала (модель отказа П-1)")

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    async with AsyncSessionLocal() as session:
        service = ProjectService(
            project_repo=SqlAlchemyProjectRepository(session),
            member_repo=_FailingMemberRepo(
                SqlAlchemyProjectMemberRepository(session)
            ),
            user_repo=SqlAlchemyUserRepository(session),
        )
        with pytest.raises(RuntimeError, match="членства"):
            await service.create_project(
                name="Проект с упавшим членством",
                code=code,
                owner_user_id=owner_id,
            )
        await session.rollback()

    async with AsyncSessionLocal() as session:
        project = await session.scalar(
            select(ProjectModel).where(ProjectModel.code == code)
        )
        memberships = await session.scalar(
            select(func.count())
            .select_from(ProjectMemberModel)
            .where(ProjectMemberModel.user_id == owner_id)
        )
    assert project is None, "исключение обязано откатить INSERT проекта (П-1)"
    assert memberships == 0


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
            organization_id=gate_ctx["org_ids"][0],
        )
        await session.commit()
        gate_ctx["project_ids"].append(project.id)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        updated = await service.change_owner(
            project.id, second_owner, actor=_actor(first_owner)
        )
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


async def test_change_owner_to_none_is_rejected(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Проект нельзя оставить без владельца — явное решение по F-1.

    `new_owner_id=None` запрещён: проект без `owner_user_id` не получает
    `gip`-членства, после R3.1 (П-3 «нет членства — нет доступа») он стал бы
    невидим всем, кроме администратора, а прежний владелец, понижённый до
    `observer`, сохранил бы чтение. Состояние проверяется как «не изменилось»:
    и колонка, и членство `gip` остаются на месте.
    """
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
        with pytest.raises(ProjectOwnerRequiredError, match="без владельца"):
            await service.change_owner(project.id, None, actor=_actor(owner_id))
        await session.rollback()

    async with AsyncSessionLocal() as session:
        stored = await SqlAlchemyProjectRepository(session).get_by_id(project.id)
        member = await SqlAlchemyProjectMemberRepository(
            session
        ).get_by_project_and_user(project.id, owner_id)

    assert stored is not None
    assert stored.owner_user_id == owner_id, "владелец не должен сниматься"
    assert member is not None
    assert member.role_in_project is ProjectMemberRole.GIP


async def test_change_owner_unknown_project_raises(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Смена владельца несуществующего проекта — `ProjectNotFoundError`."""
    owner_id = await _make_user(gate_ctx)
    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectNotFoundError):
            await _service(session).change_owner(
                uuid4(), owner_id, actor=_actor(owner_id)
            )


# ---------- F-1: право менять владельца и валидация цели ----------


async def _project_with_owner(
    ctx: dict[str, list[UUID]],
    owner_id: UUID | None,
    name: str = "Проект F-1",
) -> UUID:
    """Проект, созданный штатным путём (П-1), с записью id в teardown."""
    async with AsyncSessionLocal() as session:
        project = await _service(session).create_project(
            name=name,
            code=f"F1-{uuid4()}",
            owner_user_id=owner_id,
            organization_id=ctx["org_ids"][0],
        )
        await session.commit()
        ctx["project_ids"].append(project.id)
        return project.id


async def _add_member(
    project_id: UUID,
    user_id: UUID,
    role: ProjectMemberRole,
) -> None:
    async with AsyncSessionLocal() as session:
        await SqlAlchemyProjectMemberRepository(session).upsert(
            ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=role,
            )
        )
        await session.commit()


async def test_observer_member_cannot_change_owner(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """`observer` проекта не может сменить владельца (аудит F-1, сценарий 1).

    До правки это выродилось бы в самоэскалацию: гвард R3.1 станет
    membership-based, а сервис прав не проверял — любой участник сделал бы
    себя владельцем через `PATCH /owner`.
    """
    owner_id = await _make_user(gate_ctx)
    observer_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)
    await _add_member(project_id, observer_id, ProjectMemberRole.OBSERVER)

    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectOwnerChangeDeniedError):
            await _service(session).change_owner(
                project_id, observer_id, actor=_actor(observer_id)
            )
        await session.rollback()

    await _assert_owner_unchanged(project_id, owner_id)


async def test_group_lead_member_cannot_change_owner(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """`group_lead` (участник, не ГИП) не может сменить владельца.

    Матрица §3.2 даёт `GROUP_LEAD` операцию `MEMBERS`, но передача владения
    выдаёт роль `gip` — это повышение; правило ужесточено сознательно до
    полного `can()` в R3.2 (обоснование — docstring сервиса).
    """
    owner_id = await _make_user(gate_ctx)
    lead_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)
    await _add_member(project_id, lead_id, ProjectMemberRole.GROUP_LEAD)

    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectOwnerChangeDeniedError):
            await _service(session).change_owner(
                project_id, lead_id, actor=_actor(lead_id, UserRole.GROUP_LEAD)
            )
        await session.rollback()

    await _assert_owner_unchanged(project_id, owner_id)


async def test_project_admin_can_change_owner(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Администратор (роль `ADMIN`) может сменить владельца чужого проекта."""
    owner_id = await _make_user(gate_ctx)
    new_owner_id = await _make_user(gate_ctx)
    admin_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)

    async with AsyncSessionLocal() as session:
        updated = await _service(session).change_owner(
            project_id, new_owner_id, actor=_actor(admin_id, UserRole.ADMIN)
        )
        await session.commit()
        assert updated.owner_user_id == new_owner_id

    await _assert_owner_unchanged(project_id, new_owner_id)


async def test_deprecated_admin_flag_no_longer_allows_change(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """R2.x: легаси-флаг `is_admin` прав не даёт — нужна роль `ADMIN`.

    До R2.x `_is_admin` в `ProjectService` читал флаг как совместимость F-5.
    После вытеснения флага единственный носитель привилегии — роль, поэтому
    актор с `role=OBSERVER` и флагом `is_admin=True` получает отказ, а не
    право смены владельца.
    """
    owner_id = await _make_user(gate_ctx)
    new_owner_id = await _make_user(gate_ctx)
    flag_admin_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)

    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectOwnerChangeDeniedError):
            await _service(session).change_owner(
                project_id,
                new_owner_id,
                actor=_actor(flag_admin_id, UserRole.OBSERVER, is_admin=True),
            )
        await session.rollback()

    # Отказ не оставил следов: владелец остался прежним (owner_id).
    await _assert_owner_unchanged(project_id, owner_id)


async def test_project_gip_member_can_restore_owner_column(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Участник с ролью `gip` проходит проверку даже при пустой колонке.

    Моделируется рассогласованное (легаси) состояние: `gip`-членство есть, а
    `owner_user_id` потерян. Право ГИПа проекта не должно зависеть от
    deprecated-колонки — иначе восстановить инвариант П-1 некому, кроме
    администратора. Восстановление идёт идемпотентным путём (владелец = актор):
    передать проект третьему лицу из такого состояния нельзя — вторую строку
    `gip` отвергнет `uq_project_members_one_gip` (известная находка m-6,
    лечится отдельно).
    """
    gip_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, gip_id)

    async with AsyncSessionLocal() as session:
        project = await SqlAlchemyProjectRepository(session).get_by_id(project_id)
        assert project is not None
        project.owner_user_id = None
        await SqlAlchemyProjectRepository(session).save(project)
        await session.commit()

    async with AsyncSessionLocal() as session:
        restored = await _service(session).change_owner(
            project_id, gip_id, actor=_actor(gip_id)
        )
        await session.commit()
        assert restored.owner_user_id == gip_id

    await _assert_owner_unchanged(project_id, gip_id)


async def test_ownerless_project_can_be_claimed_by_gip_role(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Безвладельный проект назначает ГИП/ORG_HEAD/ADMIN, но не наблюдатель.

    Легаси-путь `bootstrap_admin --assign-legacy-projects`: у такого проекта нет
    ни владельца, ни членства, поэтому право определяется глобальной ролью
    (`CREATE` (E1) по матрице §3.2). `OBSERVER` не должен присвоить бесхозный
    проект, иначе 25 легаси-проектов достались бы любому зарегистрированному.
    """
    gip_id = await _make_user(gate_ctx)
    observer_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, None, "Проект без владельца F-1")

    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectOwnerChangeDeniedError):
            await _service(session).change_owner(
                project_id, observer_id, actor=_actor(observer_id)
            )
        await session.rollback()
    await _assert_owner_unchanged(project_id, None)

    async with AsyncSessionLocal() as session:
        updated = await _service(session).change_owner(
            project_id, gip_id, actor=_actor(gip_id, UserRole.GIP)
        )
        await session.commit()
        assert updated.owner_user_id == gip_id

    await _assert_owner_unchanged(project_id, gip_id)


async def test_change_owner_validates_target_user(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Целевой владелец проверяется до записи: 404 вместо `IntegrityError`.

    Сценарий 2 аудита F-1: несуществующий UUID доходил до `upsert` и падал
    `IntegrityError` (500); деактивированная учётка сделала бы проект
    неуправляемым.
    """
    owner_id = await _make_user(gate_ctx)
    admin_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)

    async with AsyncSessionLocal() as session:
        service = _service(session)
        with pytest.raises(ProjectOwnerNotFoundError, match="не найден"):
            await service.change_owner(
                project_id, uuid4(), actor=_actor(admin_id, UserRole.ADMIN)
            )
        await session.rollback()

    inactive_id = await _make_user(gate_ctx)
    async with AsyncSessionLocal() as session:
        stored = await SqlAlchemyUserRepository(session).get_by_id(inactive_id)
        assert stored is not None
        stored.is_active = False
        await SqlAlchemyUserRepository(session).save(stored)
        await session.commit()

    async with AsyncSessionLocal() as session:
        with pytest.raises(ProjectOwnerInactiveError, match="деактивирован"):
            await _service(session).change_owner(
                project_id, inactive_id, actor=_actor(admin_id, UserRole.ADMIN)
            )
        await session.rollback()

    await _assert_owner_unchanged(project_id, owner_id)


async def _assert_owner_unchanged(
    project_id: UUID,
    expected_owner_id: UUID | None,
) -> None:
    """Владелец в БД равен ожидаемому (после отказа операция не пишет)."""
    async with AsyncSessionLocal() as session:
        stored = await SqlAlchemyProjectRepository(session).get_by_id(project_id)
    assert stored is not None
    assert stored.owner_user_id == expected_owner_id


# ---------- G-B07 (MINOR): организация цели add_member / change_owner ----------


async def test_change_owner_rejects_foreign_or_null_org_target(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Владельцем нельзя сделать пользователя другой организации или без неё.

    Доступ это не давало (политика и так fail-closed), но строка
    `owner_user_id`/членства оставалась бы несогласованной с организацией
    проекта. Отказ — до понижения прежнего ГИПа и до записи нового владельца.
    """
    owner_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)
    foreign_id, no_org_id, _, _ = await _make_outside_users(gate_ctx)

    for target_id in (foreign_id, no_org_id):
        async with AsyncSessionLocal() as session:
            with pytest.raises(ProjectOwnerOrganizationMismatchError):
                await _service(session).change_owner(
                    project_id, target_id, actor=_actor(owner_id)
                )
            await session.rollback()

    await _assert_owner_unchanged(project_id, owner_id)
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        assert await repo.get_by_project_and_user(project_id, foreign_id) is None
        assert await repo.get_by_project_and_user(project_id, no_org_id) is None


async def test_add_member_rejects_foreign_or_null_org_user(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Участником нельзя добавить пользователя другой организации или без неё."""
    owner_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)
    foreign_id, no_org_id, foreign_email, no_org_email = (
        await _make_outside_users(gate_ctx)
    )

    for email in (foreign_email, no_org_email):
        async with AsyncSessionLocal() as session:
            with pytest.raises(ProjectMemberOrganizationMismatchError):
                await _member_service(session).add_member(
                    project_id,
                    email=email,
                    role_in_project=ProjectMemberRole.OBSERVER,
                    actor=_actor(owner_id),
                )
            await session.rollback()

    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyProjectMemberRepository(session)
        assert await repo.get_by_project_and_user(project_id, foreign_id) is None
        assert await repo.get_by_project_and_user(project_id, no_org_id) is None


async def test_add_member_allows_same_org_user(
    gate_ctx: dict[str, list[UUID]],
) -> None:
    """Контроль: пользователь той же организации добавляется как раньше."""
    owner_id = await _make_user(gate_ctx)
    colleague_id = await _make_user(gate_ctx)
    project_id = await _project_with_owner(gate_ctx, owner_id)
    async with AsyncSessionLocal() as session:
        colleague = await SqlAlchemyUserRepository(session).get_by_id(colleague_id)
        assert colleague is not None and colleague.email
        member = await _member_service(session).add_member(
            project_id,
            email=colleague.email,
            role_in_project=ProjectMemberRole.GROUP_LEAD,
            actor=_actor(owner_id),
        )
        await session.commit()
    assert member.user_id == colleague_id
    assert member.role_in_project is ProjectMemberRole.GROUP_LEAD
