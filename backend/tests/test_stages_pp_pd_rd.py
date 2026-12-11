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

from backend.src.adapters.api.dependencies import (
    get_current_user,
    get_release_stage_repo,
)
from backend.src.adapters.api.errors import register_domain_exception_handlers
from backend.src.adapters.api.routes.release_stages import router as stages_router
from backend.src.adapters.db.models.release_stage import ReleaseStageModel
from backend.src.adapters.db.repositories.release_stage_repo import (
    SqlAlchemyReleaseStageRepository,
)
from backend.src.domain.entities.user import User
from backend.src.domain.services.spine_pull_validation import (
    PullValidationError,
    parse_k0_preset,
    parse_k0_sections,
)
from backend.src.domain.value_objects.enums import (
    UNKNOWN_STAGE_REASON,
    StageType,
    UnknownStageError,
    UserRole,
    normalize_incoming_stage,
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


# ---------- Роут: дефект данных → 409, не 500 ----------


class _BrokenStageRepo:
    """Репозиторий, который на неизвестной стадии отказывает домена."""

    async def list_by_project(self, project_id):
        raise UnknownStageError("EP", object_label=f"релиз-этап {uuid4()}")


class _StageRepoStub:
    """Репозиторий с одной строкой этапа стадии `PP`."""

    async def list_by_project(self, project_id):
        from backend.src.domain.entities.release_stage import ReleaseStage

        now = datetime.now(UTC)
        return [
            ReleaseStage(
                project_id=project_id,
                name="Этап ПП",
                stage=StageType.PP,
                status="plan",
                created_at=now,
                updated_at=now,
            )
        ]


def _app(repo) -> FastAPI:
    app = FastAPI()
    app.include_router(stages_router)
    register_domain_exception_handlers(app)
    app.dependency_overrides[get_current_user] = lambda: User(
        id=uuid4(), name="Test", role=UserRole.GIP
    )
    app.dependency_overrides[get_release_stage_repo] = lambda: repo
    from backend.src.adapters.api.access import enforce_ownership

    app.dependency_overrides[enforce_ownership] = lambda: None
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_unknown_stage_route_returns_409_not_500() -> None:
    """Чтение списка этапов с неизвестной стадией — 409 и внятный `detail`."""
    app = _app(_BrokenStageRepo())
    async with _client(app) as client:
        response = await client.get(
            "/api/release-stages", params={"project_id": str(uuid4())}
        )

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "EP" in detail
    assert "релиз-этап" in detail
    assert UNKNOWN_STAGE_REASON in detail


@pytest.mark.asyncio(loop_scope="function")
async def test_pp_stage_route_reads_normally() -> None:
    """Стадия `PP` — штатное значение: список этапов читается как обычно."""
    app = _app(_StageRepoStub())
    async with _client(app) as client:
        response = await client.get(
            "/api/release-stages", params={"project_id": str(uuid4())}
        )

    assert response.status_code == 200, response.text
    assert response.json()[0]["stage"] == "PP"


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
