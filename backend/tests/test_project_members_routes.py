"""Маршруты управления составом проекта (шаг R2.5, аудит F-1).

Блокер приёмки `audit_gip_membership_isolation.md` (F-1): членство нельзя было
выдать через HTTP — маршрутов состава не было, `ProjectMemberServiceDep` не был
подключён ни к одному роутеру, `change_owner` недоступен по HTTP. Здесь
проверяется именно HTTP-поверхность `routes/project_members.py` с **живым**
гвардом `enforce_ownership`: подменены только `get_current_user`, репозитории
(в памяти) и сборка сервисов, поэтому отказ по изоляции (404) и по правам
(403/409) приходит из настоящей политики, а не из заглушки.

Матрица кейсов (требование шага):

* добавление участника по email → он видит проект (200 на `GET /projects/{id}`);
* снятие участника → он получает 404 (fail-closed);
* `GIP` **чужого** проекта (участник-наблюдатель) не может добавлять → 403;
* `OBSERVER` не может добавлять → 403 (ролевой гейт);
* наблюдатель читает список участников (200);
* второй `gip`, понижение и снятие владельца — 409;
* смена владельца по HTTP работает (`PATCH /projects/{id}/owner`).

Мутационная проверка шага: если убрать доменную проверку права на добавление
участника (`ProjectMemberService._ensure_can_manage` для не-`ADMIN`/не-`gip`),
падает `test_gip_of_other_project_cannot_add_member` (роль `GIP` проходит
матрицу, поэтому спасает только доменное правило).
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api import routes as routes_ns
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.services.project_member_service import (
    ProjectMemberService,
)
from backend.src.domain.services.project_service import ProjectService
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

# ---------- репозитории в памяти ----------


class _ProjectRepo:
    """Проекты в памяти: гвард читает `get_by_id`, смена владельца — `save`."""

    def __init__(self, *projects: Project) -> None:
        self.projects = {project.id: project for project in projects}

    async def get_by_id(self, project_id: UUID) -> Project | None:
        return self.projects.get(project_id)

    async def get_all(self, limit: int = 100, offset: int = 0) -> list[Project]:
        return list(self.projects.values())[offset : offset + limit]

    async def save(self, project: Project) -> Project:
        self.projects[project.id] = project
        return project

    async def delete(self, project_id: UUID) -> None:  # pragma: no cover
        self.projects.pop(project_id, None)


class _MemberRepo:
    """Членство в памяти: ровно те методы порта, которые зовёт сервис."""

    def __init__(self, *rows: ProjectMember) -> None:
        self.rows = {row.id: row for row in rows}

    async def get_by_id(self, member_id: UUID) -> ProjectMember | None:
        return self.rows.get(member_id)

    async def get_by_id_and_project(
        self, member_id: UUID, project_id: UUID
    ) -> ProjectMember | None:
        row = self.rows.get(member_id)
        if row is None or row.project_id != project_id:
            return None
        return row

    async def get_by_project(self, project_id: UUID) -> list[ProjectMember]:
        return [row for row in self.rows.values() if row.project_id == project_id]

    async def get_by_project_and_user(
        self, project_id: UUID, user_id: UUID
    ) -> ProjectMember | None:
        return next(
            (
                row
                for row in self.rows.values()
                if row.project_id == project_id and row.user_id == user_id
            ),
            None,
        )

    async def save(self, member: ProjectMember) -> ProjectMember:
        self.rows[member.id] = member
        return member

    async def upsert(self, member: ProjectMember) -> ProjectMember:
        existing = await self.get_by_project_and_user(
            member.project_id, member.user_id
        )
        if existing is not None:
            existing.role_in_project = member.role_in_project
            return existing
        self.rows[member.id] = member
        return member

    async def delete(self, member_id: UUID) -> None:
        self.rows.pop(member_id, None)


class _UserRepo:
    """Пользователи в памяти: добавление адресуется email-ом."""

    def __init__(self, *users: User) -> None:
        self.users = {user.id: user for user in users}

    async def get_by_id(self, user_id: UUID) -> User | None:
        return self.users.get(user_id)

    async def get_by_email(self, email: str) -> User | None:
        return next(
            (user for user in self.users.values() if user.email == email), None
        )

    async def get_by_telegram_id(self, telegram_id: int):  # pragma: no cover
        return None

    async def get_all_with_telegram(self) -> list[User]:  # pragma: no cover
        return []

    async def save(self, user: User) -> User:
        self.users[user.id] = user
        return user


class _SectionRepo:
    """Разделы для сервиса не нужны: методы состава их не читают."""

    async def get_by_id(self, section_id: UUID):  # pragma: no cover
        return None

    async def list_by_project(self, project_id: UUID):  # pragma: no cover
        return []

    async def list_codes(self, project_id: UUID):  # pragma: no cover
        return []


class _MemberSectionRepo:
    async def list_sections(self, member_id: UUID):  # pragma: no cover
        return []

    async def count_sections(self, member_id: UUID):  # pragma: no cover
        return 0


# ---------- мир теста и приложение ----------

#: Организация мира теста (G-B07: пользователь и проект — в одной организации,
#: иначе живой гвард ответит 404 раньше проверок состава).
ORG = uuid4()


class _World:
    """Пользователи, проект и репозитории в памяти; живут весь тест."""

    def __init__(self) -> None:
        now = datetime.now(UTC)
        self.gip = User(
            id=uuid4(),
            name="ГИП проекта",
            role=UserRole.GIP,
            email="gip@example.com",
            organization_id=ORG,
        )
        # `GIP` чужого проекта: по проекту он только наблюдатель.
        self.other_gip = User(
            id=uuid4(),
            name="ГИП чужого проекта",
            role=UserRole.GIP,
            email="other-gip@example.com",
            organization_id=ORG,
        )
        self.observer = User(
            id=uuid4(),
            name="Наблюдатель",
            role=UserRole.OBSERVER,
            email="observer@example.com",
            organization_id=ORG,
        )
        self.inactive = User(
            id=uuid4(),
            name="Деактивированный",
            role=UserRole.OBSERVER,
            email="inactive@example.com",
            is_active=False,
            organization_id=ORG,
        )
        self.project = Project(
            name="Проект состава",
            code="MEM-1",
            owner_user_id=self.gip.id,
            organization_id=ORG,
            created_at=now,
            updated_at=now,
        )
        self.gip_membership = ProjectMember(
            project_id=self.project.id,
            user_id=self.gip.id,
            role_in_project=ProjectMemberRole.GIP,
        )
        self.other_gip_membership = ProjectMember(
            project_id=self.project.id,
            user_id=self.other_gip.id,
            role_in_project=ProjectMemberRole.OBSERVER,
        )
        self.project_repo = _ProjectRepo(self.project)
        self.member_repo = _MemberRepo(
            self.gip_membership, self.other_gip_membership
        )
        self.user_repo = _UserRepo(
            self.gip, self.other_gip, self.observer, self.inactive
        )

    def member_service(self) -> ProjectMemberService:
        return ProjectMemberService(
            member_repo=self.member_repo,
            section_repo=_SectionRepo(),
            member_section_repo=_MemberSectionRepo(),
            project_repo=self.project_repo,
            user_repo=self.user_repo,
        )

    def project_service(self) -> ProjectService:
        return ProjectService(
            project_repo=self.project_repo,
            member_repo=self.member_repo,
            user_repo=self.user_repo,
        )


async def _empty_session():
    yield None


def _app(actor: User, world: _World) -> FastAPI:
    """Приложение с **живым** `enforce_ownership` и репозиториями в памяти."""
    app = FastAPI()
    app.include_router(routes_ns.project_members_router)
    app.include_router(routes_ns.projects_router)
    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = lambda: world.project_repo
    app.dependency_overrides[deps.get_project_member_repo] = (
        lambda: world.member_repo
    )
    app.dependency_overrides[deps.get_user_repo] = lambda: world.user_repo
    app.dependency_overrides[deps.get_project_member_service] = (
        world.member_service
    )
    app.dependency_overrides[deps.get_project_service] = world.project_service
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _members_path(world: _World) -> str:
    return f"/api/projects/{world.project.id}/members"


# ---------- добавление участника ----------


async def test_gip_adds_member_who_then_sees_project() -> None:
    """Добавление по email → участник видит проект; повтор идемпотентен."""
    world = _World()
    added = await _request(
        _app(world.gip, world),
        "POST",
        _members_path(world),
        {"email": world.observer.email, "role_in_project": "group_lead"},
    )

    assert added.status_code == 201, added.text
    assert added.json()["user_id"] == str(world.observer.id)
    assert added.json()["role_in_project"] == "group_lead"

    # Повторная выдача того же email — смена роли, а не вторая строка.
    again = await _request(
        _app(world.gip, world),
        "POST",
        _members_path(world),
        {"email": world.observer.email, "role_in_project": "observer"},
    )
    assert again.status_code == 201, again.text
    rows = [
        row
        for row in await world.member_repo.get_by_project(world.project.id)
        if row.user_id == world.observer.id
    ]
    assert len(rows) == 1
    assert rows[0].role_in_project is ProjectMemberRole.OBSERVER

    # Теперь участник видит проект (главный эффект переезда изоляции на членство).
    seen = await _request(
        _app(world.observer, world), "GET", f"/api/projects/{world.project.id}"
    )
    assert seen.status_code == 200, seen.text
    assert seen.json()["id"] == str(world.project.id)


async def test_removed_member_gets_404() -> None:
    """Снятие участника закрывает доступ: следующий GET проекта — 404."""
    world = _World()
    member = ProjectMember(
        project_id=world.project.id,
        user_id=world.observer.id,
        role_in_project=ProjectMemberRole.OBSERVER,
    )
    world.member_repo.rows[member.id] = member

    removed = await _request(
        _app(world.gip, world),
        "DELETE",
        f"{_members_path(world)}/{member.id}",
    )
    assert removed.status_code == 204, removed.text

    denied = await _request(
        _app(world.observer, world), "GET", f"/api/projects/{world.project.id}"
    )
    assert denied.status_code == 404, denied.text
    assert denied.json()["detail"] == NOT_FOUND_DETAIL

    # Повторное снятие — 404: членства больше нет (и чужого не раскрываем).
    again = await _request(
        _app(world.gip, world), "DELETE", f"{_members_path(world)}/{member.id}"
    )
    assert again.status_code == 404, again.text


async def test_gip_of_other_project_cannot_add_member() -> None:
    """`GIP` чужого проекта: матрица пропускает (роль GIP), домен — нет (403).

    Ключевой кейс мутационной проверки: глобальная роль `GIP` проходит
    `Operation.MEMBERS` в любом проекте, где он участник. Без доменного
    правила `_ensure_can_manage` запрос прошёл бы и добавил человека в чужой
    проект.
    """
    world = _World()

    response = await _request(
        _app(world.other_gip, world),
        "POST",
        _members_path(world),
        {"email": world.observer.email, "role_in_project": "observer"},
    )

    assert response.status_code == 403, response.text
    assert response.json()["detail"].startswith("пользователь ")
    rows = [
        row
        for row in await world.member_repo.get_by_project(world.project.id)
        if row.user_id == world.observer.id
    ]
    assert rows == [], "право проверяется до записи"


async def test_observer_cannot_add_member() -> None:
    """`OBSERVER` не добавляет участников: отказ ролевого гейта (403)."""
    world = _World()
    member = ProjectMember(
        project_id=world.project.id,
        user_id=world.observer.id,
        role_in_project=ProjectMemberRole.OBSERVER,
    )
    world.member_repo.rows[member.id] = member

    response = await _request(
        _app(world.observer, world),
        "POST",
        _members_path(world),
        {"email": world.inactive.email, "role_in_project": "observer"},
    )

    assert response.status_code == 403, response.text
    assert "Недостаточно прав" in response.json()["detail"]


# ---------- список участников ----------


async def test_observer_reads_members_list() -> None:
    """Наблюдатель видит список участников своего проекта (`READ`)."""
    world = _World()
    member = ProjectMember(
        project_id=world.project.id,
        user_id=world.observer.id,
        role_in_project=ProjectMemberRole.OBSERVER,
    )
    world.member_repo.rows[member.id] = member

    response = await _request(
        _app(world.observer, world), "GET", _members_path(world)
    )

    assert response.status_code == 200, response.text
    user_ids = {row["user_id"] for row in response.json()}
    assert user_ids == {
        str(world.gip.id),
        str(world.other_gip.id),
        str(world.observer.id),
    }


async def test_non_member_cannot_list_members() -> None:
    """Не-участник: 404 из изоляции, тело — общее «Объект не найден»."""
    world = _World()

    response = await _request(
        _app(world.observer, world), "GET", _members_path(world)
    )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


# ---------- смена роли и инварианты состава ----------


async def test_gip_changes_member_role() -> None:
    """Смена роли участника: 200 и новая роль в строке членства."""
    world = _World()
    member = ProjectMember(
        project_id=world.project.id,
        user_id=world.observer.id,
        role_in_project=ProjectMemberRole.OBSERVER,
    )
    world.member_repo.rows[member.id] = member

    response = await _request(
        _app(world.gip, world),
        "PATCH",
        f"{_members_path(world)}/{member.id}",
        {"role_in_project": "group_lead"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["role_in_project"] == "group_lead"
    stored = await world.member_repo.get_by_id(member.id)
    assert stored is not None
    assert stored.role_in_project is ProjectMemberRole.GROUP_LEAD


async def test_member_of_another_project_is_404() -> None:
    """`member_id` чужого проекта не адресуется: 404, а не мутация (F-2)."""
    world = _World()
    foreign = ProjectMember(
        project_id=uuid4(),
        user_id=world.observer.id,
        role_in_project=ProjectMemberRole.OBSERVER,
    )
    world.member_repo.rows[foreign.id] = foreign

    response = await _request(
        _app(world.gip, world),
        "PATCH",
        f"{_members_path(world)}/{foreign.id}",
        {"role_in_project": "group_lead"},
    )

    assert response.status_code == 404, response.text
    assert foreign.role_in_project is ProjectMemberRole.OBSERVER


async def test_owner_cannot_be_demoted_or_removed() -> None:
    """Владелец обязан оставаться `gip`: понижение и снятие — 409."""
    world = _World()

    demote = await _request(
        _app(world.gip, world),
        "PATCH",
        f"{_members_path(world)}/{world.gip_membership.id}",
        {"role_in_project": "observer"},
    )
    assert demote.status_code == 409, demote.text

    remove = await _request(
        _app(world.gip, world),
        "DELETE",
        f"{_members_path(world)}/{world.gip_membership.id}",
    )
    assert remove.status_code == 409, remove.text

    stored = await world.member_repo.get_by_id(world.gip_membership.id)
    assert stored is not None
    assert stored.role_in_project is ProjectMemberRole.GIP


async def test_second_gip_is_conflict() -> None:
    """Второй `gip` в проекте — 409 (частичный UNIQUE, но отказ доменный)."""
    world = _World()

    response = await _request(
        _app(world.gip, world),
        "POST",
        _members_path(world),
        {"email": world.observer.email, "role_in_project": "gip"},
    )

    assert response.status_code == 409, response.text
    assert "ГИП" in response.json()["detail"]


async def test_add_unknown_email_is_404() -> None:
    """Email без учётки — 404: состав проекта учётки не создаёт (`/api/users`)."""
    world = _World()

    response = await _request(
        _app(world.gip, world),
        "POST",
        _members_path(world),
        {"email": "nobody@example.com", "role_in_project": "observer"},
    )

    assert response.status_code == 404, response.text


async def test_add_inactive_user_is_conflict() -> None:
    """Деактивированной учётке членство не выдаётся (409)."""
    world = _World()

    response = await _request(
        _app(world.gip, world),
        "POST",
        _members_path(world),
        {"email": world.inactive.email, "role_in_project": "observer"},
    )

    assert response.status_code == 409, response.text


# ---------- смена владельца по HTTP (F-1, вторая половина) ----------


async def test_owner_change_works_over_http() -> None:
    """`PATCH /projects/{id}/owner` передаёт проект: колонка и членство (П-1)."""
    world = _World()

    response = await _request(
        _app(world.gip, world),
        "PATCH",
        f"/api/projects/{world.project.id}/owner",
        {"new_owner_id": str(world.observer.id)},
    )

    assert response.status_code == 200, response.text
    assert response.json()["owner_user_id"] == str(world.observer.id)

    stored = await world.project_repo.get_by_id(world.project.id)
    assert stored is not None
    assert stored.owner_user_id == world.observer.id
    new_owner = await world.member_repo.get_by_project_and_user(
        world.project.id, world.observer.id
    )
    assert new_owner is not None
    assert new_owner.role_in_project is ProjectMemberRole.GIP
    previous = await world.member_repo.get_by_project_and_user(
        world.project.id, world.gip.id
    )
    assert previous is not None
    assert previous.role_in_project is ProjectMemberRole.OBSERVER

    # Новый владелец видит проект; старый остался участником (понижение).
    assert (
        await _request(
            _app(world.observer, world),
            "GET",
            f"/api/projects/{world.project.id}",
        )
    ).status_code == 200
    assert (
        await _request(
            _app(world.gip, world), "GET", f"/api/projects/{world.project.id}"
        )
    ).status_code == 200


async def test_member_without_gip_cannot_change_owner() -> None:
    """Участник-наблюдатель с ролью `GIP` не передаёт владение (403 из домена)."""
    world = _World()

    response = await _request(
        _app(world.other_gip, world),
        "PATCH",
        f"/api/projects/{world.project.id}/owner",
        {"new_owner_id": str(world.other_gip.id)},
    )

    assert response.status_code == 403, response.text
    stored = await world.project_repo.get_by_id(world.project.id)
    assert stored is not None
    assert stored.owner_user_id == world.gip.id


async def test_change_owner_unknown_target_is_404() -> None:
    """Несуществующий `new_owner_id` — 404, а не `IntegrityError` (500)."""
    world = _World()

    response = await _request(
        _app(world.gip, world),
        "PATCH",
        f"/api/projects/{world.project.id}/owner",
        {"new_owner_id": str(uuid4())},
    )

    assert response.status_code == 404, response.text
    stored = await world.project_repo.get_by_id(world.project.id)
    assert stored is not None
    assert stored.owner_user_id == world.gip.id


# ---------- G-B07 (MINOR): организация цели — 409 на границе HTTP ----------


def _outside_users(world: _World) -> tuple[User, User]:
    """Пользователи вне организации проекта: чужая организация и NULL."""
    foreign = User(
        id=uuid4(),
        name="Чужой организации",
        role=UserRole.OBSERVER,
        email="foreign-org@example.com",
        organization_id=uuid4(),
    )
    no_org = User(
        id=uuid4(),
        name="Без организации",
        role=UserRole.OBSERVER,
        email="no-org@example.com",
        organization_id=None,
    )
    world.user_repo.users[foreign.id] = foreign
    world.user_repo.users[no_org.id] = no_org
    return foreign, no_org


async def test_add_member_foreign_or_null_org_is_409() -> None:
    """Добавление пользователя чужой/без организации — 409 и без членства."""
    world = _World()
    foreign, no_org = _outside_users(world)

    for target in (foreign, no_org):
        response = await _request(
            _app(world.gip, world),
            "POST",
            _members_path(world),
            {"email": target.email, "role_in_project": "observer"},
        )
        assert response.status_code == 409, response.text
        assert "организац" in response.json()["detail"]
        assert (
            await world.member_repo.get_by_project_and_user(
                world.project.id, target.id
            )
            is None
        )


async def test_change_owner_foreign_or_null_org_is_409() -> None:
    """Передача владения пользователю чужой/без организации — 409."""
    world = _World()
    foreign, no_org = _outside_users(world)

    for target in (foreign, no_org):
        response = await _request(
            _app(world.gip, world),
            "PATCH",
            f"/api/projects/{world.project.id}/owner",
            {"new_owner_id": str(target.id)},
        )
        assert response.status_code == 409, response.text
        assert "организац" in response.json()["detail"]
        assert (
            await world.member_repo.get_by_project_and_user(
                world.project.id, target.id
            )
            is None
        )
        stored = await world.project_repo.get_by_id(world.project.id)
        assert stored is not None
        assert stored.owner_user_id == world.gip.id
