"""Стадии ПП / ПД / РД: перечень, legacy `P` от СОД, терпимое чтение.

Контракт спайна ред. 2.3 (`docs/SPINE_CONTRACTS_K1_K5.md`):
- §1.3 — единый перечень стадий `PP`/`PD`/`RD`; `EP` исключён полностью,
  алиасов стадий не вводится, входящий `EP` → отказ с причиной `unknown_stage`;
- §1.3 п. 4 — код ПД в модели СОД `P` — единственный legacy-алиас `PD`:
  ГИП обязан принимать оба обозначения на чтении, отправлять только `PD`.

Терпимое чтение неизвестной стадии (решение владельца Д2): значение из БД,
которого домен не знает, даёт внятный отказ (409 + фактическое значение и
объект), а не `500` из валидатора схемы ответа. Подмены на `PD` нет.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.src.adapters.api import dependencies as deps
from backend.src.adapters.api.access import NOT_FOUND_DETAIL
from backend.src.adapters.api.errors import register_domain_exception_handlers
from backend.src.adapters.api.routes.projects import router as projects_router
from backend.src.adapters.api.routes.release_stages import router as stages_router
from backend.src.adapters.api.routes.spine import router as spine_router
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.domain.entities.project import Project
from backend.src.domain.entities.project_member import ProjectMember
from backend.src.domain.entities.release_stage import ReleaseStage
from backend.src.domain.entities.user import User
from backend.src.domain.services.spine_pull_validation import (
    PullValidationError,
    parse_k0_preset,
    parse_k0_sections,
)
from backend.src.domain.value_objects.enums import (
    STAGE_CODE_DISPLAY_LIMIT,
    UNKNOWN_STAGE_REASON,
    DomainDataError,
    ProjectMemberRole,
    StageType,
    UnknownStageError,
    UserRole,
    normalize_incoming_stage,
    safe_stage_code,
    stage_from_db,
)
from backend.tests.spine_test_utils import k0_preset_body, k0_sections_body

# ---------- Перечень стадий (§1.3) ----------


def test_stage_type_is_pp_pd_rd_only() -> None:
    """`StageType` — ровно три стадии; `ЭП` удалён, а не спрятан алиасом."""
    assert [stage.value for stage in StageType] == ["PP", "PD", "RD"]
    assert StageType.PP.value == "PP"
    # Перечень закрыт: `EP` не разбирается ни как член, ни как значение.
    with pytest.raises(ValueError):
        StageType("EP")
    # Смысл ПП (ред. 2.3 §1.3) зафиксирован в описании enum'а.
    assert "Предпроектная проработка" in (StageType.__doc__ or "")


# ---------- Legacy `P` от СОД (§1.3 п. 4) ----------


@pytest.mark.parametrize("raw", ["P", "p", " P "])
def test_incoming_legacy_p_is_pd(raw: str) -> None:
    """`P` от СОД принимается как `PD` на границе чтения."""
    assert normalize_incoming_stage(raw, field_name="project_stage") is StageType.PD


@pytest.mark.parametrize("raw", ["PP", "PD", "RD"])
def test_incoming_canonical_stages_pass(raw: str) -> None:
    """Канонические коды стадий принимаются без изменений."""
    assert normalize_incoming_stage(raw, field_name="stage").value == raw


def test_incoming_ep_rejected_with_reason() -> None:
    """Входящий `EP` отвергается: причина `unknown_stage`, значение в тексте."""
    with pytest.raises(UnknownStageError) as err:
        normalize_incoming_stage("EP", field_name="project_stage")

    assert err.value.value == "EP"
    assert err.value.reason == UNKNOWN_STAGE_REASON == "unknown_stage"
    message = str(err.value)
    assert "EP" in message
    assert "project_stage" in message


def test_incoming_unknown_stage_is_not_aliased_to_pd() -> None:
    """Неизвестное значение не подменяется на `PD`: это отказ, а не догадка."""
    with pytest.raises(UnknownStageError):
        normalize_incoming_stage("XX", field_name="stage")


# ---------- Терпимое чтение из БД (Д2) ----------


def test_stage_from_db_unknown_gives_domain_error() -> None:
    """Неизвестная стадия в строке БД — ошибка домена с объектом и значением."""
    with pytest.raises(UnknownStageError) as err:
        stage_from_db("EP", object_label="релиз-этап abc")

    message = str(err.value)
    assert "EP" in message
    assert "релиз-этап abc" in message
    assert err.value.reason == UNKNOWN_STAGE_REASON


def test_stage_from_db_does_not_alias_legacy_p() -> None:
    """`P` — код СОД, а не ГИП: в БД ГИП он тоже дефект данных, а не алиас."""
    with pytest.raises(UnknownStageError):
        stage_from_db("P", object_label="проект abc")


@pytest.mark.parametrize("raw", ["PP", "PD", "RD"])
def test_stage_from_db_canonical_values(raw: str) -> None:
    """Канонические значения БД читаются как `StageType`."""
    assert stage_from_db(raw, object_label="проект").value == raw


def test_release_stage_repo_unknown_stage_is_domain_error() -> None:
    """Маппинг строки этапа — единственная точка `StageType(...)`: без 500.

    До правки здесь стоял `StageType(model.stage)`: строка `EP` в БД давала
    `ValueError` из конструктора и `500` на чтении списка этапов.
    """
    project_id, stage_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    model = ReleaseStageModel(
        id=stage_id,
        project_id=project_id,
        name="Этап с дефектом стадии",
        stage="EP",
        status="plan",
        section_codes=[],
        created_at=now,
        updated_at=now,
    )
    repo = SqlAlchemyReleaseStageRepository(session=object())  # type: ignore[arg-type]

    with pytest.raises(UnknownStageError) as err:
        repo._to_domain(model)  # private-маппинг: проверяется он сам

    message = str(err.value)
    assert "EP" in message
    assert str(stage_id) in message


# ---------- Иерархия исключения: дефект не подменяется широким `except` ----------


def test_unknown_stage_error_is_not_value_error() -> None:
    """`UnknownStageError` **не** `ValueError` — иначе 409 недостижим (M1/S-2).

    Корневая причина находки: наследование от `ValueError` позволяло широким
    `except ValueError` в роутах перехватывать дефект данных и подменять
    обещанный `409` на `404`/`400`. Тест сторожит иерархию, а не сообщение.
    """
    assert not issubclass(UnknownStageError, ValueError)
    assert issubclass(UnknownStageError, DomainDataError)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("EP", "EP"),
        ("E\u202eP", "EP"),
        ("E\nP\t", "EP"),
        ("\u2067RD\u2069", "RD"),
        ("P\ufeffD", "PD"),
        (None, ""),
        ("x" * 40, "x" * STAGE_CODE_DISPLAY_LIMIT),
    ],
)
def test_safe_stage_code_strips_invisible_and_truncates(raw, expected) -> None:
    """Значение стадии в ответ/лог идёт без управляющих и bidi-символов (S-5)."""
    assert safe_stage_code(raw) == expected


def test_project_repo_reads_broken_stage_tolerantly_for_lists() -> None:
    """Список проектов: строка с дефектом помечается, а не роняет выборку (S-1).

    Строгий режим (карточка) по-прежнему отказывает доменом: 409 остаётся у
    карточки и синхронизации, а агрегирующее чтение отдаёт строку с пометкой.
    """
    now = datetime.now(UTC)
    model = ProjectModel(
        id=uuid4(),
        name="Проект с дефектом стадии",
        code="PRJ-EP",
        stage="EP",
        data_security_level="green",
        created_at=now,
        updated_at=now,
    )

    with pytest.raises(UnknownStageError):
        SqlAlchemyProjectRepository._to_domain(model)

    project = SqlAlchemyProjectRepository._to_domain(
        model, tolerant_stage=True
    )
    assert project.stage is None
    assert project.stage_raw == "EP"
    assert project.code == "PRJ-EP"
    # Строка с нечитаемой стадией — только для чтения, а не для записи `PD`.
    with pytest.raises(ValueError, match="неизвестной стадией"):
        SqlAlchemyProjectRepository._to_model(project)


# ---------- Роуты: дефект данных → 409, не 500 ----------
#
# `enforce_ownership` здесь **не заглушается** (аудит Г12, S-8): подменяются
# только актор и репозитории — как в `test_rfis_isolation.py`. Заглушка
# скрывала именно поведение отказа по изоляции (S-3): «чужой проект с
# испорченной стадией» обязан отвечать тем же 404, что и здоровый чужой.


def _user(role: UserRole = UserRole.GIP) -> User:
    """Актор запроса: по умолчанию ГИП (действия «вниз» доступны ему)."""
    return User(id=uuid4(), name="Test", role=role, organization_id=_ORG)


#: Организация акторов и проектов (G-B07: NULL → отказ, положительные кейсы —
#: в одной организации).
_ORG = uuid4()


async def _empty_session():
    """БД не нужна: репозитории подменены, гвард читает их же."""
    yield None


def _membership(project_id, user_id) -> ProjectMember:
    return ProjectMember(
        project_id=project_id,
        user_id=user_id,
        role_in_project=ProjectMemberRole.GIP,
    )


def _project(
    stage: StageType | None = StageType.PD, *, project_id=None
) -> Project:
    now = datetime.now(UTC)
    return Project(
        id=project_id or uuid4(),
        name="Проект",
        code="PRJ-1",
        stage=stage,
        organization_id=_ORG,
        created_at=now,
        updated_at=now,
    )


class _HealthyProjectRepo:
    """Проект читается штатно; отдаётся по id и по коду."""

    def __init__(self, project: Project) -> None:
        self.project = project
        self.code = project.code

    async def get_by_id(self, project_id):
        return self.project if project_id == self.project.id else None

    async def get_by_code(self, code):
        return self.project if code == self.project.code else None

    async def get_id_by_code(self, code):
        return self.project.id

    async def get_organization_id(self, project_id):
        return (
            self.project.organization_id
            if project_id == self.project.id
            else None
        )

    async def get_all(self, limit: int = 100, offset: int = 0):
        return [self.project]

    async def get_by_member(self, user_id, limit: int = 100, offset: int = 0):
        return [self.project]


class _BrokenProjectRepo:
    """Строку проекта нельзя прочитать как домен: id — только запросом."""

    def __init__(self, project_id) -> None:
        self.project_id = project_id
        self.code = "PRJ-1"

    async def get_by_id(self, project_id):
        raise UnknownStageError("EP", object_label=f"проект {project_id}")

    async def get_by_code(self, code):
        raise UnknownStageError("EP", object_label=f"проект {self.project_id}")

    async def get_id_by_code(self, code):
        return self.project_id

    async def get_organization_id(self, project_id):
        # Строка проекта читается без декодирования стадии: организация
        # известна (та же, что у `_user()`), поэтому участник видит 409.
        return _ORG

    async def get_all(self, limit: int = 100, offset: int = 0):
        raise UnknownStageError("EP", object_label=f"проект {self.project_id}")

    async def get_by_member(self, user_id, limit: int = 100, offset: int = 0):
        raise UnknownStageError("EP", object_label=f"проект {self.project_id}")


class _ListProjectRepo:
    """Список проектов: здоровые строки и строка с пометкой (S-1)."""

    def __init__(self, rows: list[Project]) -> None:
        self.rows = rows

    async def get_all(self, limit: int = 100, offset: int = 0):
        return self.rows

    async def get_by_member(self, user_id, limit: int = 100, offset: int = 0):
        return self.rows


class _MemberRepoStub:
    """Членство актора в проекте: `None` — чужая строка (fail-closed)."""

    def __init__(self, membership=None) -> None:
        self.membership = membership

    async def get_by_project_and_user(self, project_id, user_id):
        return self.membership


class _BrokenStageRepo:
    """Строку этапа нельзя прочитать как домен (`get` и список)."""

    def __init__(self, project_id, *, raw: str = "EP") -> None:
        self.project_id = project_id
        self.raw = raw

    async def get(self, stage_id):
        raise UnknownStageError(self.raw, object_label=f"релиз-этап {stage_id}")

    async def list_by_project(self, project_id):
        raise UnknownStageError(self.raw, object_label=f"релиз-этап {uuid4()}")

    async def project_id_of(self, stage_id):
        return self.project_id


class _StageRepoStub:
    """Репозиторий с одной строкой этапа стадии `PP` (штатное чтение)."""

    def __init__(self, project_id) -> None:
        now = datetime.now(UTC)
        self.stage = ReleaseStage(
            id=uuid4(),
            project_id=project_id,
            name="Этап ПП",
            stage=StageType.PP,
            status="plan",
            created_at=now,
            updated_at=now,
        )

    async def get(self, stage_id):
        return self.stage if stage_id == self.stage.id else None

    async def list_by_project(self, project_id):
        return [self.stage]

    async def project_id_of(self, stage_id):
        return self.stage.project_id


class _BrokenOverviewService:
    """Сервис обзора, у которого чтение этапа даёт дефект домена."""

    def __init__(self, raw: str = "EP") -> None:
        self.raw = raw

    async def build_overview(self, stage_id):
        raise UnknownStageError(self.raw, object_label=f"релиз-этап {stage_id}")


class _SyncServiceStub:
    """`SpineSyncService` с отказом домена на push (сеть не участвует)."""

    def __init__(self, *, exc: Exception | None = None) -> None:
        self.exc = exc
        self.calls: list[str] = []

    async def push_backlog_items(self, stage_id, mode="all", force=False):
        self.calls.append("k1")
        if self.exc is not None:
            raise self.exc
        raise AssertionError("push не должен доходить до сети")

    async def push_release_stage_calendar(self, stage_id, **kwargs):
        self.calls.append("k2")
        if self.exc is not None:
            raise self.exc
        raise AssertionError("push не должен доходить до сети")

    async def pull_k3(self, stage_id):
        self.calls.append("k3")
        raise AssertionError("pull не должен выполняться при дефекте строки")

    async def pull_k4(self, stage_id):
        self.calls.append("k4")
        raise AssertionError("pull не должен выполняться при дефекте строки")

    async def pull_k5(self, stage_id):
        self.calls.append("k5")
        raise AssertionError("pull не должен выполняться при дефекте строки")


def _app(router, overrides: dict) -> FastAPI:
    """Приложение роутера с живым гвардом: подменяются актор и репозитории."""
    app = FastAPI()
    app.include_router(router)
    register_domain_exception_handlers(app)
    app.dependency_overrides[deps.get_db_session] = _empty_session
    app.dependency_overrides.update(overrides)
    return app


def _stage_overrides(
    stage_repo,
    project_repo,
    member_repo,
    *,
    user=None,
    view_service=None,
    service=None,
) -> dict:
    overrides = {
        deps.get_current_user: lambda: user or _user(),
        deps.get_release_stage_repo: lambda: stage_repo,
        deps.get_project_repo: lambda: project_repo,
        deps.get_project_member_repo: lambda: member_repo,
    }
    if view_service is not None:
        overrides[deps.get_release_stage_view_service] = lambda: view_service
    if service is not None:
        overrides[deps.get_spine_sync_service] = lambda: service
    return overrides


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


def _broken_stage_detail(response) -> str:
    """Тело 409: `detail` и машинночитаемая причина контракта §1.3 п. 1."""
    body = response.json()
    assert body["reason"] == UNKNOWN_STAGE_REASON, body
    return body["detail"]


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_list_returns_409_not_500() -> None:
    """Список этапов с неизвестной стадией — 409 и внятный `detail`.

    Путь **без** локального `except ValueError` — контрольная точка: 409
    приходит от зарегистрированного обработчика.
    """
    user = _user()
    project = _project()
    app = _app(
        stages_router,
        _stage_overrides(
            _BrokenStageRepo(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
        ),
    )
    async with _client(app) as client:
        response = await client.get(
            "/api/release-stages", params={"project_id": str(project.id)}
        )

    assert response.status_code == 409, response.text
    detail = _broken_stage_detail(response)
    assert "EP" in detail
    assert "релиз-этап" in detail
    assert UNKNOWN_STAGE_REASON in detail


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_overview_returns_409_not_404() -> None:
    """Обзор этапа: дефект стадии — 409, а не 404 «этапа нет» (M1/S-2).

    До правки `except ValueError` перехватывал `UnknownStageError` (он
    наследовал `ValueError`) и подменял обещанный контрактом `409` на `404`,
    то есть дефект данных выглядел как отсутствие объекта.
    """
    user = _user()
    project = _project()
    stage_repo = _StageRepoStub(project.id)
    app = _app(
        stages_router,
        _stage_overrides(
            stage_repo,
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
            view_service=_BrokenOverviewService(),
        ),
    )
    async with _client(app) as client:
        response = await client.get(
            f"/api/release-stages/{stage_repo.stage.id}/overview"
        )

    assert response.status_code == 409, response.text
    assert "EP" in _broken_stage_detail(response)


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_overview_row_defect_409_for_member() -> None:
    """Дефект строки этапа и в гварде: участник видит 409, а не «нет этапа»."""
    user = _user()
    project = _project()
    app = _app(
        stages_router,
        _stage_overrides(
            _BrokenStageRepo(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
        ),
    )
    async with _client(app) as client:
        response = await client.get(f"/api/release-stages/{uuid4()}/overview")

    assert response.status_code == 409, response.text
    assert "EP" in _broken_stage_detail(response)


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_overview_row_defect_404_for_outsider() -> None:
    """Чужой испорченный этап неотличим от отсутствующего: 404, не 409 (S-3).

    Инвариант изоляции: гейт доступа не должен быть источником данных о
    чужом объекте. Отказ приходит **до** декодирования стадии.
    """
    user = _user()
    project = _project()
    app = _app(
        stages_router,
        _stage_overrides(
            _BrokenStageRepo(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(None),
            user=user,
        ),
    )
    async with _client(app) as client:
        response = await client.get(f"/api/release-stages/{uuid4()}/overview")

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_detail_has_no_str_exc_artifacts() -> None:
    """В тело 409 не попадает `str(exc)`: текст собран из полей и очищен (S-5).

    Значение из БД/конверта — данные: bidi-переопределение и перевод строки
    удаляются, иначе значение переформатировало бы видимый текст ответа и
    строку лога.
    """
    user = _user()
    project = _project()
    raw = "E\u202eP\n"
    app = _app(
        stages_router,
        _stage_overrides(
            _BrokenStageRepo(project.id, raw=raw),
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
        ),
    )
    async with _client(app) as client:
        response = await client.get(
            "/api/release-stages", params={"project_id": str(project.id)}
        )

    assert response.status_code == 409, response.text
    detail = _broken_stage_detail(response)
    assert "EP" in detail
    assert "\u202e" not in detail
    assert "\n" not in detail
    # Полный текст исключения (`repr` значения) в тело не уходит.
    assert "E\\u202eP" not in detail


@pytest.mark.asyncio(loop_scope="function")
async def test_pp_stage_route_reads_normally() -> None:
    """Стадия `PP` — штатное значение: список этапов читается как обычно."""
    user = _user()
    project = _project()
    app = _app(
        stages_router,
        _stage_overrides(
            _StageRepoStub(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
        ),
    )
    async with _client(app) as client:
        response = await client.get(
            "/api/release-stages", params={"project_id": str(project.id)}
        )

    assert response.status_code == 200, response.text
    assert response.json()[0]["stage"] == "PP"


@pytest.mark.asyncio(loop_scope="function")
async def test_sync_unknown_stage_returns_409_not_400() -> None:
    """Синхронизация этапа: дефект стадии — 409, а не 400 «плохой запрос»."""
    user = _user()
    project = _project()
    stage_repo = _StageRepoStub(project.id)
    service = _SyncServiceStub(
        exc=UnknownStageError(
            "EP", object_label=f"релиз-этап {stage_repo.stage.id}"
        )
    )
    app = _app(
        spine_router,
        _stage_overrides(
            stage_repo,
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
            service=service,
        ),
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/release-stages/{stage_repo.stage.id}/sync",
            json={"contracts": ["K1"]},
        )

    assert response.status_code == 409, response.text
    assert "EP" in _broken_stage_detail(response)
    assert service.calls == ["k1"]


@pytest.mark.parametrize("contract", ["k3", "k4", "k5"])
@pytest.mark.asyncio(loop_scope="function")
async def test_pull_unknown_stage_returns_409(contract: str) -> None:
    """Pull К3/К4/К5: дефект стадии этапа — доменный 409, СОД не вызывается."""
    user = _user()
    project = _project()
    service = _SyncServiceStub()
    app = _app(
        spine_router,
        _stage_overrides(
            _BrokenStageRepo(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(_membership(project.id, user.id)),
            user=user,
            service=service,
        ),
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/spine/projects/{project.code}/pull/{contract}",
            json={"release_stage_id": str(uuid4())},
        )

    assert response.status_code == 409, response.text
    assert "EP" in _broken_stage_detail(response)
    assert service.calls == []


@pytest.mark.asyncio(loop_scope="function")
async def test_pull_foreign_stage_404_not_409() -> None:
    """Чужой испорченный этап в pull — тот же 404, что и отсутствующий (S-3)."""
    user = _user()
    project = _project()
    app = _app(
        spine_router,
        _stage_overrides(
            _BrokenStageRepo(project.id),
            _HealthyProjectRepo(project),
            _MemberRepoStub(None),
            user=user,
            service=_SyncServiceStub(),
        ),
    )
    async with _client(app) as client:
        response = await client.post(
            f"/api/spine/projects/{project.code}/pull/k3",
            json={"release_stage_id": str(uuid4())},
        )

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_foreign_project_broken_stage_404_not_409() -> None:
    """Карточка чужого проекта с испорченной стадией — 404 без данных (S-3)."""
    user = _user()
    project_id = uuid4()
    app = _app(
        projects_router,
        {
            deps.get_current_user: lambda: user,
            deps.get_project_repo: lambda: _BrokenProjectRepo(project_id),
            deps.get_project_member_repo: lambda: _MemberRepoStub(None),
        },
    )
    async with _client(app) as client:
        response = await client.get(f"/api/projects/{project_id}")

    assert response.status_code == 404, response.text
    assert response.json()["detail"] == NOT_FOUND_DETAIL


@pytest.mark.asyncio(loop_scope="function")
async def test_own_project_broken_stage_409() -> None:
    """Свой проект с испорченной стадией — доменный 409, дефект не скрыт."""
    user = _user()
    project_id = uuid4()
    app = _app(
        projects_router,
        {
            deps.get_current_user: lambda: user,
            deps.get_project_repo: lambda: _BrokenProjectRepo(project_id),
            deps.get_project_member_repo: lambda: _MemberRepoStub(
                _membership(project_id, user.id)
            ),
        },
    )
    async with _client(app) as client:
        response = await client.get(f"/api/projects/{project_id}")

    assert response.status_code == 409, response.text
    assert "EP" in _broken_stage_detail(response)


@pytest.mark.asyncio(loop_scope="function")
async def test_list_projects_marks_broken_row_and_returns_all() -> None:
    """Список проектов отдаётся целиком: дефектная строка помечена (S-1)."""
    user = _user()
    healthy = _project()
    broken = _project(project_id=uuid4())
    broken = Project(
        id=broken.id,
        name="Проект с дефектом",
        code="PRJ-2",
        stage=None,
        stage_raw="EP",
        created_at=broken.created_at,
        updated_at=broken.updated_at,
    )
    app = _app(
        projects_router,
        {
            deps.get_current_user: lambda: user,
            deps.get_project_repo: lambda: _ListProjectRepo([healthy, broken]),
        },
    )
    async with _client(app) as client:
        response = await client.get("/api/projects")

    assert response.status_code == 200, response.text
    rows = response.json()
    assert len(rows) == 2
    assert rows[0]["stage"] == "PD"
    assert rows[0]["stage_raw"] is None
    assert rows[1]["stage"] is None
    assert rows[1]["stage_raw"] == "EP"
    assert rows[1]["code"] == "PRJ-2"


# ---------- К0: стадия из конверта СОД ----------


def test_k0_sections_accepts_legacy_p_as_pd() -> None:
    """К0-a с `project_stage="P"` принимается и хранится как `PD`."""
    snapshot, _ = parse_k0_sections(k0_sections_body("PRJ-1"))

    assert snapshot.project_stage == "PD"


def test_k0_sections_accepts_pp() -> None:
    """К0-a с `project_stage="PP"` принимается (стадия введена ред. 2.3)."""
    snapshot, _ = parse_k0_sections(
        k0_sections_body("PRJ-1", project_stage="PP", preset_key="PP:residential")
    )

    assert snapshot.project_stage == "PP"


def test_k0_sections_rejects_ep() -> None:
    """К0-a с `project_stage="EP"` отклоняется целиком: `unknown_stage`."""
    with pytest.raises(PullValidationError) as err:
        parse_k0_sections(
            k0_sections_body("PRJ-1", project_stage="EP", preset_key="EP:residential")
        )

    message = str(err.value)
    assert "EP" in message
    assert "project_stage" in message
    assert UNKNOWN_STAGE_REASON in message


def test_k0_preset_accepts_legacy_p_as_pd() -> None:
    """К0-b со `stage="P"` принимается и приводится к `PD`."""
    preset = parse_k0_preset(k0_preset_body())

    assert preset.stage == "PD"


def test_k0_preset_rejects_ep() -> None:
    """К0-b со `stage="EP"` отклоняется: стадии `ЭП` в перечне нет."""
    with pytest.raises(PullValidationError) as err:
        parse_k0_preset(k0_preset_body(stage="EP"))

    assert "EP" in str(err.value)
