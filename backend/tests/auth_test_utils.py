"""Общие тестовые auth-заглушки для роут-тестов (шаг 6.1).

Файл держит **два** поколения хелперов:

* `apply_auth_overrides` — старая заглушка (`enforce_ownership` подменяется
  целиком). Это источник долга №1, реестр которого считает
  `test_auth_test_utils_debt.py`; убирать хелпер нельзя, пока модули-должники
  на него опираются;
* хелперы живого гварда (долг №1, батчи 1–5) — `make_actor`,
  `project_repo_stub`, `member_repo_stub`, `empty_session`: подменяется не сам
  гвард, а ровно то, что он читает. Они общие для нескольких модулей, чтобы
  фейк проекта и членства не копировался по каждому модулю.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from fastapi import FastAPI

from backend.src.adapters.api.access import enforce_ownership
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole

# Администратор по умолчанию: роут-тесты проверяют бизнес-логику, не роли.
# Привилегия — роль `ADMIN` (R2.x): флаг `is_admin` намеренно `False`, чтобы
# возврат чтения флага в проверки прав ронял эти тесты, а не проходил молча.
TEST_USER = User(
    name="Тестовый пользователь",
    email="test@example.com",
    role=UserRole.ADMIN,
    is_admin=False,
)

#: «Членство в любом проекте» — метка для `member_repo_stub` в бизнес-кейсах:
#: они проверяют форму ответа, а не изоляцию. Изоляционные кейсы обязаны
#: передавать конкретный id проекта, иначе негатив ничего не доказывает.
PERMISSIVE_MEMBERSHIP = object()

#: Организация по умолчанию для живого гварда (G-B07): NULL-организация у
#: пользователя или проекта — отказ, поэтому и актор (`make_actor`), и проект
#: (`project_repo_stub`) бизнес-кейсов по умолчанию в одной организации.
#: Изоляционные кейсы чужой организации передают свой `organization_id`.
DEFAULT_ORG = uuid4()


def apply_auth_overrides(app: FastAPI, user: User | None = None) -> None:
    """Замокать JWT и guard изоляции проекта для тестового приложения."""
    app.dependency_overrides[get_current_user] = lambda: user or TEST_USER
    app.dependency_overrides[enforce_ownership] = lambda: None


def make_actor(
    role: UserRole = UserRole.GIP, organization_id: UUID | None = DEFAULT_ORG
) -> User:
    """Актор изоляционных кейсов — **не** администратор, гвард его проверяет.

    Роль `GIP` проходит по матрице прав и на чтение, и на запись, поэтому 404 в
    негативном кейсе приходит от гварда изоляции, а не от ролевого гейта.
    `organization_id` по умолчанию — `DEFAULT_ORG` (как у `project_repo_stub`);
    явный `None` — кейс NULL-организации (fail-closed).
    """
    return User(
        id=uuid4(), name="member", role=role, organization_id=organization_id
    )


def project_repo_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует.

    Фейк намеренно «всеядный» по id: отсутствие проекта проверяют отдельные
    кейсы, а изоляционный негатив обязан получать 404 от политики доступа, а
    не от «строки нет».
    """

    async def _get_by_id(project_id):
        return Project(
            id=project_id,
            name="P",
            code="P",
            owner_user_id=uuid4(),
            organization_id=DEFAULT_ORG,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def member_repo_stub(scope) -> AsyncMock:
    """Членство актора: `PERMISSIVE_MEMBERSHIP` — везде, id проекта — только
    там, `None` — нигде.

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект (мутация «членство всем»), обязан ронять
    негативные кейсы модулей на живом гварде.
    """

    async def _get_by_project_and_user(project_id, user_id):
        if scope is PERMISSIVE_MEMBERSHIP or project_id == scope:
            return ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


async def empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None
