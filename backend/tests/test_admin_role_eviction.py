"""R2.x: админ-привилегия — роль `ADMIN`, а не легаси-флаг `users.is_admin`.

Шаг R2.x вытеснил флаг из логики прав. Флаг остался полем модели и полем
ответа API (`AuthUserRead.is_admin`, вычисляется из роли), но **ни одна
проверка прав его не читает**. Этот файл стережёт каждое переведённое место
по отдельности: `_project`, `require_admin_on_write`, ветка журнала агента,
`require_gip_or_admin` и `_ensure_stage_access` в `routes/spine.py`,
`list_projects`, `effective_role`, `AuthUserRead`.

Как читаются кейсы: пользователь с `role=OBSERVER` и `is_admin=True` обязан
получать отказ, а пользователь с `role=ADMIN` и `is_admin=False` —
проходить. Если вернуть чтение флага в любое из мест, соответствующий тест
падает; это и есть мутационная проверка шага (см. отчёт).

Отказ изоляции в R2.3 — **404** (fail-closed, правило П-3), поэтому у кейсов
`_project`/`_ensure_stage_access` ожидается 404, а не 403: изоляция больше не
различает «чужой» и «несуществующий» объект.

Тесты юнит-уровня: репозитории — `AsyncMock`, запросы — синтетический
`Request`. БД не нужна, поэтому файл не зависит от состояния
`gip_assistant`.
"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request

from backend.src.adapters.api.access import (
    AUTH_GUARDED,
    _project,
    effective_role,
    enforce_ownership,
    require_admin_on_write,
    require_gip_or_admin,
    require_operation,
)
from backend.src.adapters.api.dependencies import get_current_user
from backend.src.adapters.api.routes.projects import list_projects
from backend.src.adapters.api.routes.spine import _ensure_stage_access
from backend.src.application.dto.auth import AuthUserProfileRead, AuthUserRead
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import ProjectMemberRole, UserRole
from backend.src.domain.value_objects.permissions import Operation

#: Организация акторов и проектов этих кейсов (G-B07: положительные кейсы
#: обязаны быть в одной организации; NULL → отказ).
_ORG = uuid4()


def _admin() -> User:
    """Администратор: роль есть, легаси-флаг намеренно не выставлен."""
    return User(id=uuid4(), name="Администратор", role=UserRole.ADMIN)


def _flag_only() -> User:
    """Легаси-носитель без роли: таких пользователей флаг поднимать не должен."""
    return User(id=uuid4(), name="Флагованный", role=UserRole.OBSERVER, is_admin=True)


def _owner(role: UserRole = UserRole.GIP) -> User:
    return User(
        id=uuid4(), name=role.value.lower(), role=role, organization_id=_ORG
    )


def _make_project(owner_id=None) -> Project:
    now = datetime.now(UTC)
    return Project(
        id=uuid4(),
        name="Проект",
        code="P",
        owner_user_id=owner_id,
        organization_id=_ORG,
        created_at=now,
        updated_at=now,
    )


def _request(
    path: str = "/api/agents/rfi/log",
    method: str = "GET",
    query: str = "",
) -> Request:
    """Синтетический запрос: гварду нужны path, метод и query-строка."""
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": query.encode(),
            "headers": [],
            "client": ("test", 1234),
            "server": ("test", 80),
            "path_params": {},
        }
    )


def _member_repo(membership=None):
    """Репозиторий членства: `membership` или «членства нет» (R2.3)."""
    return AsyncMock(
        get_by_project_and_user=AsyncMock(return_value=membership)
    )


def _membership(project_id, user_id):
    return ProjectMember(
        project_id=project_id,
        user_id=user_id,
        role_in_project=ProjectMemberRole.GIP,
    )


async def _enforce(user: User, path: str = "/api/agents/rfi/log", query: str = ""):
    """Прогнать `enforce_ownership` с фейковыми репозиториями."""
    kwargs = {
        name: AsyncMock()
        for name in (
            "project_repo",
            "member_repo",
            "document_repo",
            "version_repo",
            "revision_repo",
            "change_repo",
            "goal_repo",
            "decision_repo",
            "management_repo",
            "task_repo",
            "premise_repo",
            "action_repo",
            "result_repo",
            "norm_repo",
            "entity_type_repo",
            "entity_repo",
            "cross_task_repo",
            "standard_repo",
            "document_link_repo",
            "decision_link_repo",
            "stage_repo",
            "backlog_repo",
            # G-B08: ветка plan_id в enforce_ownership (план → решение → проект).
            "plan_repo",
        )
    }
    await enforce_ownership(_request(path, query=query), user, **kwargs)


# ---------- `_project`: изоляция проекта ----------


async def test_project_guard_allows_admin_role_without_flag():
    """`_project`: роль `ADMIN` открывает чужой проект без членства и флага."""
    project = _make_project(owner_id=uuid4())
    repo = AsyncMock()
    repo.get_by_id.return_value = project

    assert (
        await _project(project.id, _admin(), repo, _member_repo()) is project
    )


async def test_project_guard_denies_flag_without_admin_role():
    """`_project`: флаг без роли `ADMIN` доступа не даёт — 404 (fail-closed)."""
    project = _make_project(owner_id=uuid4())
    repo = AsyncMock()
    repo.get_by_id.return_value = project

    with pytest.raises(HTTPException) as err:
        await _project(project.id, _flag_only(), repo, _member_repo())
    assert err.value.status_code == 404


async def test_project_guard_allows_member_regardless_of_role():
    """`_project`: доступ даёт членство, а не владение и не админ-привилегия."""
    owner = _owner(UserRole.GIP)
    project = _make_project(owner_id=owner.id)
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    member_repo = _member_repo(_membership(project.id, owner.id))

    assert await _project(project.id, owner, repo, member_repo) is project


async def test_project_guard_denies_owner_column_without_membership():
    """`_project`: колонка владельца без членства доступа не даёт (R2.3)."""
    owner = _owner(UserRole.GIP)
    project = _make_project(owner_id=owner.id)
    repo = AsyncMock()
    repo.get_by_id.return_value = project

    with pytest.raises(HTTPException) as err:
        await _project(project.id, owner, repo, _member_repo())
    assert err.value.status_code == 404


async def test_project_guard_keeps_404_for_missing_project():
    """`_project`: отсутствие проекта — 404 (права не маскируют отсутствие)."""
    repo = AsyncMock()
    repo.get_by_id.return_value = None

    with pytest.raises(HTTPException) as err:
        await _project(uuid4(), _admin(), repo, _member_repo())
    assert err.value.status_code == 404


# ---------- `require_admin_on_write`: глобальный справочник ----------


async def test_admin_on_write_allows_admin_role_without_flag():
    """Запись справочника: роль `ADMIN` проходит, флаг не нужен."""
    assert await require_admin_on_write(_request(method="POST"), _admin()) is None


async def test_admin_on_write_denies_flag_without_admin_role():
    """Запись справочника: флаг без роли `ADMIN` — 403."""
    with pytest.raises(HTTPException) as err:
        await require_admin_on_write(_request(method="POST"), _flag_only())
    assert err.value.status_code == 403


async def test_admin_on_write_allows_reading_for_observer():
    """Чтение справочника открыто любой аутентифицированной роли."""
    observer = _owner(UserRole.OBSERVER)
    assert await require_admin_on_write(_request(method="GET"), observer) is None


# ---------- журнал агента без project_id: право из матрицы ----------


async def test_agent_journal_allows_gip_by_matrix():
    """`GET /agents/rfi/log` без проекта: `GIP` проходит по `READ_GLOBAL_JOURNALS`."""
    assert await _enforce(_owner(UserRole.GIP)) is None


async def test_agent_journal_allows_admin_role():
    """Журнал без проекта: `ADMIN` проходит (матрица даёт полный доступ)."""
    assert await _enforce(_admin()) is None


async def test_agent_journal_denies_observer():
    """Журнал без проекта: `OBSERVER` — 403 (права в матрице нет)."""
    with pytest.raises(HTTPException) as err:
        await _enforce(_owner(UserRole.OBSERVER))
    assert err.value.status_code == 403


async def test_agent_journal_denies_flag_without_journal_right():
    """Журнал без проекта: флаг без роли доступа не даёт (403)."""
    with pytest.raises(HTTPException) as err:
        await _enforce(_flag_only())
    assert err.value.status_code == 403


def test_agent_journal_gate_sits_behind_authentication():
    """Анонимного доступа нет: гвард идёт после `get_current_user` (401)."""
    assert any(
        getattr(dep, "dependency", None) is get_current_user
        for dep in AUTH_GUARDED
    )


async def test_require_operation_denies_by_role():
    """`require_operation` — та же матрица: `OBSERVER` не читает журналы."""
    with pytest.raises(HTTPException) as err:
        require_operation(_owner(UserRole.OBSERVER), Operation.READ_GLOBAL_JOURNALS)
    assert err.value.status_code == 403
    assert require_operation(_admin(), Operation.READ_GLOBAL_JOURNALS) is None


# ---------- spine: действия «вниз» и доступ к этапу ----------


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.GIP])
def test_spine_mutations_allow_admin_and_gip(role: UserRole) -> None:
    """`ADMIN` проходит мутации спайна наравне с `GIP` (аудит R3.1, F3)."""
    user = User(id=uuid4(), name=role.value, role=role)
    assert require_gip_or_admin(user) is None


@pytest.mark.parametrize("role", [UserRole.OBSERVER, UserRole.GROUP_LEAD])
def test_spine_mutations_deny_other_roles(role: UserRole) -> None:
    """`GROUP_LEAD`/`OBSERVER` на мутациях спайна — 403 (прежнее правило)."""
    user = User(id=uuid4(), name=role.value, role=role)
    with pytest.raises(HTTPException) as err:
        require_gip_or_admin(user)
    assert err.value.status_code == 403


def test_spine_mutations_deny_flag_without_role() -> None:
    """Флаг без роли не открывает мутации спайна."""
    with pytest.raises(HTTPException) as err:
        require_gip_or_admin(_flag_only())
    assert err.value.status_code == 403


async def test_stage_access_allows_admin_role_on_foreign_project():
    """`_ensure_stage_access`: роль `ADMIN` открывает этап чужого проекта."""
    stage = SimpleNamespace(project_id=uuid4())
    repo = AsyncMock()
    repo.get_by_id.return_value = _make_project(owner_id=uuid4())

    assert (
        await _ensure_stage_access(stage, _admin(), repo, _member_repo())
        is None
    )


async def test_stage_access_allows_member_of_project():
    """`_ensure_stage_access`: доступ к этапу — по членству в проекте (R2.3)."""
    user = _owner(UserRole.GROUP_LEAD)
    project = _make_project(owner_id=uuid4())
    stage = SimpleNamespace(project_id=project.id)
    repo = AsyncMock()
    repo.get_by_id.return_value = project
    member_repo = _member_repo(_membership(project.id, user.id))

    assert (
        await _ensure_stage_access(stage, user, repo, member_repo) is None
    )


async def test_stage_access_denies_flag_without_admin_role():
    """`_ensure_stage_access`: флаг без роли и без членства — 404 (fail-closed)."""
    stage = SimpleNamespace(project_id=uuid4())
    repo = AsyncMock()
    repo.get_by_id.return_value = _make_project(owner_id=uuid4())

    with pytest.raises(HTTPException) as err:
        await _ensure_stage_access(stage, _flag_only(), repo, _member_repo())
    assert err.value.status_code == 404


# ---------- список проектов: ветка «видит все» ----------


async def test_list_projects_admin_branch_is_role_based():
    """`list_projects`: роль `ADMIN` → `get_all` (все проекты)."""
    repo = AsyncMock()
    repo.get_all.return_value = []
    repo.get_by_member.return_value = []

    assert await list_projects(repo, _admin(), limit=10, offset=0) == []
    repo.get_all.assert_awaited_once()
    repo.get_by_member.assert_not_awaited()


async def test_list_projects_flag_only_gets_member_projects():
    """`list_projects`: флаг без роли `ADMIN` не расширяет выборку до всех."""
    repo = AsyncMock()
    repo.get_all.return_value = []
    repo.get_by_member.return_value = []
    user = _flag_only()

    assert await list_projects(repo, user, limit=10, offset=0) == []
    repo.get_by_member.assert_awaited_once_with(
        user.id, limit=10, offset=0
    )
    repo.get_all.assert_not_awaited()


# ---------- `effective_role` и контракт ответа ----------


def test_effective_role_ignores_flag():
    """Гейт матрицы: роль берётся из `User.role`, флаг не поднимает её."""
    assert effective_role(_flag_only()) is UserRole.OBSERVER
    assert effective_role(_admin()) is UserRole.ADMIN


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (UserRole.ADMIN, True),
        (UserRole.GIP, False),
        (UserRole.ORG_HEAD, False),
        (UserRole.GROUP_LEAD, False),
        (UserRole.OBSERVER, False),
    ],
)
def test_auth_payload_is_admin_field_is_derived_from_role(
    role: UserRole, expected: bool
) -> None:
    """`AuthUserRead.is_admin` — производное от роли, а не из `users.is_admin`."""
    reader = AuthUserRead.model_validate(
        User(name="Пользователь", role=role, is_admin=not expected)
    )
    assert reader.is_admin is expected


def test_auth_profile_inherits_derived_admin_field():
    """`GET /auth/me` (`AuthUserProfileRead`) отдаёт то же вычисленное поле."""
    profile = AuthUserProfileRead.model_validate(
        User(name="Администратор", role=UserRole.ADMIN, is_admin=False)
    )
    assert profile.is_admin is True
