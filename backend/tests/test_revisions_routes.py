"""Тесты роутов Revision (17 тестов).

Используем httpx.AsyncClient + ASGITransport.

Долг №1, батч 3 (ветка `fix/gip-isolation-batch3`): гвард
(`enforce_ownership`) здесь **живой** — общего хелпера `apply_auth_overrides`
в модуле нет. Подменяются только актор, сессия и репозитории, которые читает
гвард; решение о доступе принимает доменная политика
(`domain/services/project_access.py`). Переведены все три ветки гварда,
которые встречаются в маршрутах модуля: `document_id`
(список/создание редакции документа), `revision_id` (редакция по id, её
изменения, стоп-флаг) и `change_id` (решение по изменению). Отказ изоляции
проверяется парными кейсами («участник → 200/201/204» и «чужой → 404 с телом
`NOT_FOUND_DETAIL`»), плюс мета-тест «гвард не заглушён».

Цепочки гварда в этом модуле длинные (`change → revision → document →
project`), поэтому фейки отдают **существующие** звенья: единственный
источник 404 в негативном кейсе — решение политики доступа, а не «объекта
нет» (мутации M1/M2 в записке `_analysis/gip_debt1_batch3.md`).
"""

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import (
    NOT_FOUND_DETAIL,
    enforce_ownership,
    require_permission,
)
from backend.src.adapters.api.dependencies import (
    get_change_service,
    get_current_user,
    get_revision_decision_service,
    get_revision_service,
    get_stop_flag_service,
)
from backend.src.adapters.api.routes.revisions import router as revisions_router
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.user import User
from backend.src.domain.value_objects.enums import (
    ChangeStatus,
    ProjectMemberRole,
    RevisionDecisionType,
    UserRole,
)
from backend.tests.auth_test_utils import DEFAULT_ORG, TEST_USER

# Роль участника в изоляционных кейсах — ГИП: порядок зависимостей
# `[*AUTH_GUARDED, *ROLE_GUARD]` пропускает его и на чтение, и на запись,
# поэтому 404 в негативном кейсе приходит именно от гварда изоляции, а не от
# ролевого гейта.
ACTOR_ROLE = UserRole.GIP

#: «Членство в любом проекте» — фейк для бизнес-кейсов модуля: они проверяют
#: форму ответа, а не изоляцию. Изоляционные кейсы обязаны передавать
#: конкретный id проекта, иначе негатив ничего не доказывает.
_PERMISSIVE = object()

#: Плейсхолдер в теле запроса: подставляется id объекта из пути кейса
#: (тело и путь обязаны ссылаться на один и тот же объект — иначе позитив
#: падает на валидации DTO, а не на проверке доступа).
_ID = "<id>"

#: (метод, JSON-тело, ожидаемый код для участника) — операции над редакцией
#: документа (ветка гварда `document_id`).
DOCUMENT_OPERATIONS = [
    ("GET", None, 200),
    (
        "POST",
        {
            "document_id": _ID,
            "version": 2,
            "source": "test",
            "notified": False,
            "stop_flag": False,
        },
        201,
    ),
]

#: Операции над редакцией по id (ветка гварда `revision_id`).
REVISION_OPERATIONS = [
    ("GET", "", None, 200),
    ("GET", "/changes", None, 200),
    (
        "POST",
        "/changes",
        {"revision_id": _ID, "field": "title", "status": "added"},
        201,
    ),
    (
        "POST",
        "/stop-flags",
        {"revision_id": _ID, "reason": "Blocking issue", "resolved": False},
        201,
    ),
]

#: Решение по изменению (ветка гварда `change_id`).
CHANGE_OPERATIONS = [
    (
        "POST",
        "/decision",
        {"change_id": _ID, "decision": "accepted", "decided_by": None},
        201,
    ),
]


async def _empty_session():
    """Сессия-заглушка: гварду в этих кейсах БД не нужна."""
    yield None


def _make_revision(
    id: UUID = None,
    document_id: UUID = None,
    version: int = 1,
    source: str = "test",
    notified: bool = False,
    stop_flag: bool = False,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок revision."""
    revision = AsyncMock()
    revision.id = id or uuid4()
    revision.document_id = document_id or uuid4()
    revision.version = version
    revision.date = None
    revision.source = source
    revision.notified = notified
    revision.stop_flag = stop_flag
    revision.created_at = created_at or datetime.now(UTC)
    revision.updated_at = updated_at or datetime.now(UTC)
    return revision


def _make_change(
    id: UUID = None,
    revision_id: UUID = None,
    field: str = "title",
    status: ChangeStatus = ChangeStatus.ADDED,
    old_value: str = None,
    new_value: str = "new title",
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок change."""
    change = AsyncMock()
    change.id = id or uuid4()
    change.revision_id = revision_id or uuid4()
    change.field = field
    change.status = status
    change.old_value = old_value
    change.new_value = new_value
    change.created_at = created_at or datetime.now(UTC)
    change.updated_at = updated_at or datetime.now(UTC)
    return change


def _make_decision(
    id: UUID = None,
    change_id: UUID = None,
    decision: RevisionDecisionType = RevisionDecisionType.ACCEPTED,
    decided_by: UUID = None,
    deadline: date = None,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок revision decision."""
    decision_obj = AsyncMock()
    decision_obj.id = id or uuid4()
    decision_obj.change_id = change_id or uuid4()
    decision_obj.decision = decision
    decision_obj.decided_by = decided_by
    decision_obj.deadline = deadline
    decision_obj.created_at = created_at or datetime.now(UTC)
    decision_obj.updated_at = updated_at or datetime.now(UTC)
    return decision_obj


def _make_stop_flag(
    id: UUID = None,
    revision_id: UUID = None,
    reason: str = "Blocking issue",
    resolved: bool = False,
    created_at: datetime = None,
    updated_at: datetime = None,
):
    """Создать мок stop flag."""
    stop_flag = AsyncMock()
    stop_flag.id = id or uuid4()
    stop_flag.revision_id = revision_id or uuid4()
    stop_flag.reason = reason
    stop_flag.resolved = resolved
    stop_flag.created_at = created_at or datetime.now(UTC)
    stop_flag.updated_at = updated_at or datetime.now(UTC)
    return stop_flag


def _project_stub() -> AsyncMock:
    """Репозиторий проекта для гварда: проект с запрошенным id существует."""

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


def _member_repo_stub(scope) -> AsyncMock:
    """Членство актора: `_PERMISSIVE` — везде, id проекта — только там, None — нигде.

    Ключ по id проекта — предмет проверки, а не подгонка: фейк, начавший
    отдавать членство на любой проект (мутация «членство всем»), обязан ронять
    негативные кейсы.
    """

    async def _get_by_project_and_user(project_id, user_id):
        if scope is _PERMISSIVE or project_id == scope:
            return ProjectMember(
                project_id=project_id,
                user_id=user_id,
                role_in_project=ProjectMemberRole.GIP,
            )
        return None

    return AsyncMock(
        get_by_project_and_user=AsyncMock(side_effect=_get_by_project_and_user)
    )


def _document_repo_stub(project_id: UUID) -> AsyncMock:
    """Документ для гварда: читается `get_by_id`, владелец — его проект."""

    async def _get_by_id(document_id):
        return SimpleNamespace(id=document_id, project_id=project_id)

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _revision_repo_stub() -> AsyncMock:
    """Редакция для гварда: читается `get_by_id`, ссылается на документ."""

    async def _get_by_id(revision_id):
        return SimpleNamespace(id=revision_id, document_id=uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _change_repo_stub() -> AsyncMock:
    """Изменение для гварда: читается `get_by_id`, ссылается на редакцию."""

    async def _get_by_id(change_id):
        return SimpleNamespace(id=change_id, revision_id=uuid4())

    return AsyncMock(get_by_id=AsyncMock(side_effect=_get_by_id))


def _app(
    *,
    revisions,
    changes,
    decisions,
    stop_flags,
    actor: User = TEST_USER,
    member_scope=_PERMISSIVE,
    document_project_id: UUID | None = None,
) -> FastAPI:
    """Приложение из роутера редакций с живым гвардом.

    `document_project_id` — проект документа (и транзитивно редакции и
    изменения через `document_id`/`revision_id`); единственный входной ключ
    цепочки доступа, поэтому негатив и позитив отличаются ровно им.
    """
    app = FastAPI()
    app.include_router(revisions_router)

    app.dependency_overrides[get_current_user] = lambda: actor
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides[deps.get_project_repo] = _project_stub
    app.dependency_overrides[deps.get_project_member_repo] = lambda: (
        _member_repo_stub(member_scope)
    )
    app.dependency_overrides[deps.get_document_repo] = lambda: (
        _document_repo_stub(document_project_id or uuid4())
    )
    app.dependency_overrides[deps.get_revision_repo] = _revision_repo_stub
    app.dependency_overrides[deps.get_change_repo] = _change_repo_stub

    app.dependency_overrides[get_revision_service] = lambda: revisions
    app.dependency_overrides[get_change_service] = lambda: changes
    app.dependency_overrides[get_revision_decision_service] = lambda: decisions
    app.dependency_overrides[get_stop_flag_service] = lambda: stop_flags
    return app


async def _request(app: FastAPI, method: str, path: str, body=None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.request(method, path, json=body)


def _body(body: dict | None, object_id: UUID) -> dict | None:
    """Тело кейса с подставленным id объекта из пути (`_ID` → UUID)."""
    if body is None:
        return None
    return {
        key: (str(object_id) if value == _ID else value)
        for key, value in body.items()
    }


def _prime_revision_ops(revisions, changes, stop_flags) -> None:
    """Ответы сервисов для парных позитивов по редакции (ветка `revision_id`)."""
    revisions.get_by_id.return_value = _make_revision()
    revisions.list_by_document.return_value = []
    changes.list_by_revision.return_value = []
    changes.create.return_value = _make_change(field="title")
    stop_flags.create.return_value = _make_stop_flag()


class TestRevisionsRoutes:
    """Тесты роутов Revision."""

    @pytest.fixture
    async def mock_revision_service(self):
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_document = AsyncMock()
        service.create = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def mock_change_service(self):
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_revision = AsyncMock()
        service.create = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def mock_decision_service(self):
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_change = AsyncMock()
        service.create = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def mock_stop_flag_service(self):
        service = AsyncMock()
        service.get_by_id = AsyncMock()
        service.list_by_revision = AsyncMock()
        service.create = AsyncMock()
        service.delete = AsyncMock()
        return service

    @pytest.fixture
    async def client(
        self,
        mock_revision_service,
        mock_change_service,
        mock_decision_service,
        mock_stop_flag_service,
    ):
        """AsyncClient с живым гвардом и моками сервисов."""
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
        )

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac

        app.dependency_overrides.clear()

    async def test_create_revision(self, client, mock_revision_service):
        """POST /api/documents/{id}/revisions — 201."""
        document_id = uuid4()
        created = _make_revision(
            id=uuid4(),
            document_id=document_id,
            version=2,
        )
        mock_revision_service.create.return_value = created

        response = await client.post(
            f"/api/documents/{document_id}/revisions",
            json={
                "document_id": str(document_id),
                "version": 2,
                "date": None,
                "source": "test",
                "notified": False,
                "stop_flag": False,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["version"] == 2
        assert "id" in data

    async def test_list_revisions(self, client, mock_revision_service):
        """GET /api/documents/{id}/revisions — список."""
        document_id = uuid4()
        rev1 = _make_revision(id=uuid4(), version=2)
        rev2 = _make_revision(id=uuid4(), version=1)
        mock_revision_service.list_by_document.return_value = [rev1, rev2]

        response = await client.get(f"/api/documents/{document_id}/revisions")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        assert data[0]["version"] == 2

    async def test_get_revision_by_id(self, client, mock_revision_service):
        """GET /api/revisions/{id} — 200."""
        revision_id = uuid4()
        rev = _make_revision(id=revision_id, version=1)
        mock_revision_service.get_by_id.return_value = rev

        response = await client.get(f"/api/revisions/{revision_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(revision_id)

    async def test_get_revision_not_found(self, client, mock_revision_service):
        """GET /api/revisions/{nonexistent} — 404."""
        revision_id = uuid4()
        mock_revision_service.get_by_id.return_value = None

        response = await client.get(f"/api/revisions/{revision_id}")

        assert response.status_code == 404

    async def test_create_change(self, client, mock_change_service):
        """POST /api/revisions/{id}/changes — 201."""
        revision_id = uuid4()
        created = _make_change(
            id=uuid4(),
            revision_id=revision_id,
            field="title",
            status=ChangeStatus.ADDED,
            new_value="new title",
        )
        mock_change_service.create.return_value = created

        response = await client.post(
            f"/api/revisions/{revision_id}/changes",
            json={
                "revision_id": str(revision_id),
                "field": "title",
                "status": "added",
                "old_value": None,
                "new_value": "new title",
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["field"] == "title"
        assert data["status"] == "added"

    async def test_list_changes(self, client, mock_change_service):
        """GET /api/revisions/{id}/changes — список."""
        revision_id = uuid4()
        change_obj = _make_change(id=uuid4(), field="description")
        mock_change_service.list_by_revision.return_value = [change_obj]

        response = await client.get(f"/api/revisions/{revision_id}/changes")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["field"] == "description"

    async def test_create_decision(self, client, mock_decision_service):
        """POST /api/changes/{id}/decision — 201."""
        change_id = uuid4()
        created = _make_decision(
            id=uuid4(),
            change_id=change_id,
            decision=RevisionDecisionType.ACCEPTED,
        )
        mock_decision_service.create.return_value = created

        response = await client.post(
            f"/api/changes/{change_id}/decision",
            json={
                "change_id": str(change_id),
                "decision": "accepted",
                "decided_by": None,
                "deadline": None,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["decision"] == "accepted"

    async def test_create_stop_flag(self, client, mock_stop_flag_service):
        """POST /api/revisions/{id}/stop-flags — 201."""
        revision_id = uuid4()
        created = _make_stop_flag(
            id=uuid4(),
            revision_id=revision_id,
            reason="Blocking issue",
        )
        mock_stop_flag_service.create.return_value = created

        response = await client.post(
            f"/api/revisions/{revision_id}/stop-flags",
            json={
                "revision_id": str(revision_id),
                "reason": "Blocking issue",
                "resolved": False,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["reason"] == "Blocking issue"

    async def test_create_revision_invalid_version(
        self, client, mock_revision_service
    ):
        """POST с version < 1 — 422."""
        document_id = uuid4()

        response = await client.post(
            f"/api/documents/{document_id}/revisions",
            json={"version": 0},
        )

        assert response.status_code == 422

    async def test_create_change_empty_field(self, client, mock_change_service):
        """POST с пустым field — 422."""
        revision_id = uuid4()

        response = await client.post(
            f"/api/revisions/{revision_id}/changes",
            json={"field": "", "status": "added", "new_value": "x"},
        )

        assert response.status_code == 422

    # ============================================================
    # Изоляция редакций по членству (долг №1, батч 3)
    # ============================================================

    def test_guard_is_not_stubbed(
        self,
        mock_revision_service,
        mock_change_service,
        mock_decision_service,
        mock_stop_flag_service,
    ):
        """Защита от повторной тихой заглушки гварда (долг №1).

        Кейс падает, если кто-то снова наденет общий хелпер-заглушку или
        снимет гвард с роутера: тогда изоляционные кейсы снова ничего не
        докажут.
        """
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
        )

        assert enforce_ownership not in app.dependency_overrides
        assert require_permission not in app.dependency_overrides
        router_guards = {item.dependency for item in revisions_router.dependencies}
        assert enforce_ownership in router_guards, (
            "роутер редакций потерял гвард изоляции: изоляционные кейсы "
            "модуля перестанут что-либо доказывать"
        )

    async def test_foreign_document_revisions_404(
        self, mock_revision_service, mock_change_service,
        mock_decision_service, mock_stop_flag_service,
    ):
        """Редакции чужого документа не читаются и не создаются: 404 гварда.

        Сервисы-моки отдают «успешные» ответы, поэтому при снятой защите кейс
        получает 200/201 и падает — он измеряет именно отказ гварда.
        """
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        foreign_project_id = uuid4()
        document_id = uuid4()
        mock_revision_service.list_by_document.return_value = []
        mock_revision_service.create.return_value = _make_revision(
            document_id=document_id
        )
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=own_project_id,
            document_project_id=foreign_project_id,
        )

        for method, body, _ in DOCUMENT_OPERATIONS:
            response = await _request(
                app,
                method,
                f"/api/documents/{document_id}/revisions",
                _body(body, document_id),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,body,expected", DOCUMENT_OPERATIONS)
    async def test_member_document_revisions_allowed(
        self, method, body, expected, mock_revision_service,
        mock_change_service, mock_decision_service, mock_stop_flag_service,
    ):
        """Парный кейс: редакции своего документа доступны участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        document_id = uuid4()
        mock_revision_service.list_by_document.return_value = []
        mock_revision_service.create.return_value = _make_revision(
            document_id=document_id
        )
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=project_id,
            document_project_id=project_id,
        )

        response = await _request(
            app,
            method,
            f"/api/documents/{document_id}/revisions",
            _body(body, document_id),
        )

        assert response.status_code == expected, (method, response.text)

    async def test_foreign_revision_404(
        self, mock_revision_service, mock_change_service,
        mock_decision_service, mock_stop_flag_service,
    ):
        """Чужая редакция, её изменения и стоп-флаг — 404 от гварда."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        revision_id = uuid4()
        _prime_revision_ops(
            mock_revision_service, mock_change_service, mock_stop_flag_service
        )
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=own_project_id,
            document_project_id=uuid4(),
        )

        for method, suffix, body, _ in REVISION_OPERATIONS:
            response = await _request(
                app, method, f"/api/revisions/{revision_id}{suffix}",
                _body(body, revision_id),
            )
            assert response.status_code == 404, (method, suffix, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, (method, suffix)

    @pytest.mark.parametrize("method,suffix,body,expected", REVISION_OPERATIONS)
    async def test_member_revision_allowed(
        self, method, suffix, body, expected, mock_revision_service,
        mock_change_service, mock_decision_service, mock_stop_flag_service,
    ):
        """Парный кейс: та же редакция доступна участнику её проекта."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        revision_id = uuid4()
        _prime_revision_ops(
            mock_revision_service, mock_change_service, mock_stop_flag_service
        )
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=project_id,
            document_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/revisions/{revision_id}{suffix}",
            _body(body, revision_id),
        )

        assert response.status_code == expected, (method, suffix, response.text)

    async def test_foreign_change_decision_404(
        self, mock_revision_service, mock_change_service,
        mock_decision_service, mock_stop_flag_service,
    ):
        """Решение по чужому изменению — 404 от гварда (ветка `change_id`)."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        own_project_id = uuid4()
        change_id = uuid4()
        mock_decision_service.create.return_value = _make_decision()
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=own_project_id,
            document_project_id=uuid4(),
        )

        for method, suffix, body, _ in CHANGE_OPERATIONS:
            response = await _request(
                app, method, f"/api/changes/{change_id}{suffix}",
                _body(body, change_id),
            )
            assert response.status_code == 404, (method, response.text)
            assert response.json()["detail"] == NOT_FOUND_DETAIL, method

    @pytest.mark.parametrize("method,suffix,body,expected", CHANGE_OPERATIONS)
    async def test_member_change_decision_allowed(
        self, method, suffix, body, expected, mock_revision_service,
        mock_change_service, mock_decision_service, mock_stop_flag_service,
    ):
        """Парный кейс: решение по своему изменению доступно участнику."""
        actor = User(
            id=uuid4(), name="member", role=ACTOR_ROLE, organization_id=DEFAULT_ORG
        )
        project_id = uuid4()
        change_id = uuid4()
        mock_decision_service.create.return_value = _make_decision()
        app = _app(
            revisions=mock_revision_service,
            changes=mock_change_service,
            decisions=mock_decision_service,
            stop_flags=mock_stop_flag_service,
            actor=actor,
            member_scope=project_id,
            document_project_id=project_id,
        )

        response = await _request(
            app, method, f"/api/changes/{change_id}{suffix}",
            _body(body, change_id),
        )

        assert response.status_code == expected, (method, suffix, response.text)
