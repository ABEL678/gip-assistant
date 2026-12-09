"""Тесты реестра ExternalId: идемпотентность и частичный UNIQUE (шаг 5.1).

Интеграционные (реальная БД, savepoint-изоляция). Проверяют:
- `get_or_none` матчит только активную пару `(source, external_id)`;
- повтор активной пары → игнор (существующая запись) либо IntegrityError
  на прямом INSERT (частичный UNIQUE `WHERE is_active`);
- supersede: новая версия payload выключает старую ссылку;
- внутренние UUID не выходят в DTO обмена.
"""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.src.adapters.db.models.external_id_link import ExternalIdLinkModel
from backend.src.adapters.db.models.project import Project
from backend.src.adapters.db.repositories.external_id_link_repo import (
    SqlAlchemyExternalIdLinkRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.application.dto.spine import ExternalIdLinkRead
from backend.src.domain.entities.external_id_link import (
    ExternalIdLink,
    ExternalIdLinkConflictError,
)
from backend.src.domain.value_objects.enums import (
    ExternalIdObjectType,
    ExternalIdSource,
)


@pytest.fixture
async def session():
    """Сессия с SAVEPOINT: данные теста откатываются."""
    async with AsyncSessionLocal() as s:
        async with s.begin():
            savepoint = await s.begin_nested()
            yield s
            await savepoint.rollback()


async def _seed_project(session) -> object:
    project_id = uuid4()
    session.add(
        Project(
            id=project_id,
            name="ExternalId Test Project",
            code=f"EXT-{uuid4().hex[:8]}",
            stage="PD",
        )
    )
    await session.flush()
    return project_id


def _link(
    *,
    external_id: str = "SOD-BI-0001",
    payload_version: str = "k1.v1",
    idempotency_key: str | None = None,
    object_id: object = None,
    object_type: ExternalIdObjectType = ExternalIdObjectType.BACKLOG_ITEM,
    source: ExternalIdSource = ExternalIdSource.SOD,
    is_active: bool = True,
    payload_hash: str | None = None,
) -> ExternalIdLink:
    return ExternalIdLink(
        object_type=object_type,
        object_id=object_id or uuid4(),
        source=source,
        external_id=external_id,
        payload_version=payload_version,
        idempotency_key=idempotency_key or f"{external_id}:{payload_version}",
        is_active=is_active,
        payload_hash=payload_hash,
    )


@pytest.mark.asyncio(loop_scope="function")
async def test_external_id_link_get_or_none(session):
    """Нет записи → None; активная → ссылка; inactive не матчится."""
    repo = SqlAlchemyExternalIdLinkRepository(session)

    assert await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-NONE") is None

    saved = await repo.save(_link(external_id="SOD-BI-0002"))
    found = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-0002")
    assert found is not None
    assert found.id == saved.id
    assert found.external_id == "SOD-BI-0002"

    await session.execute(
        text("UPDATE external_id_links SET is_active = false WHERE id = :id"),
        {"id": saved.id},
    )
    await session.flush()
    assert await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-0002") is None


@pytest.mark.asyncio(loop_scope="function")
async def test_external_id_link_partial_unique_index(session):
    """Повтор активной пары: repo.save — игнор, прямой INSERT — IntegrityError."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    object_id = uuid4()
    first = await repo.save(
        _link(
            external_id="SOD-BI-1000",
            idempotency_key="SOD-BI-1000:k1.v1",
            object_id=object_id,
        )
    )

    # Идемпотентность через репозиторий: тот же объект и та же версия payload.
    second = await repo.save(
        _link(
            external_id="SOD-BI-1000",
            idempotency_key="SOD-BI-1000:k1.v1",
            object_id=object_id,
        )
    )
    assert second.id == first.id
    count = (
        await session.execute(
            text(
                "SELECT count(*) FROM external_id_links "
                "WHERE source = 'sod' AND external_id = 'SOD-BI-1000'"
            )
        )
    ).scalar_one()
    assert count == 1

    # Частичный UNIQUE на уровне БД: прямой INSERT дубля невозможен.
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(
                ExternalIdLinkModel(
                    object_type=ExternalIdObjectType.TASK.value,
                    object_id=uuid4(),
                    source=ExternalIdSource.SOD.value,
                    external_id="SOD-BI-1000",
                    payload_version="k1.v1",
                    idempotency_key="SOD-BI-1000:k1.v1-direct",
                    is_active=True,
                )
            )
            await session.flush()


@pytest.mark.asyncio(loop_scope="function")
async def test_save_v2_while_v1_active_raises_conflict(session):
    """Новая версия payload при активной v1 → ExternalIdLinkConflictError."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    object_id = uuid4()
    first = await repo.save(
        _link(
            external_id="SOD-BI-4000",
            payload_version="k1.v1",
            idempotency_key="SOD-BI-4000:k1.v1",
            object_id=object_id,
        )
    )

    with pytest.raises(ExternalIdLinkConflictError):
        await repo.save(
            _link(
                external_id="SOD-BI-4000",
                payload_version="k1.v2",
                idempotency_key="SOD-BI-4000:k1.v2",
                object_id=object_id,
            )
        )

    # Другой объект с тем же external_id — тоже конфликт доменного правила.
    with pytest.raises(ExternalIdLinkConflictError):
        await repo.save(
            _link(
                external_id="SOD-BI-4000",
                payload_version="k1.v1",
                idempotency_key="SOD-BI-4000:k1.v1",
                object_id=uuid4(),
            )
        )

    active = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-4000")
    assert active is not None
    assert active.id == first.id
    assert active.payload_version == "k1.v1"


@pytest.mark.asyncio(loop_scope="function")
async def test_deactivate_then_save_new_version(session):
    """deactivate → повторный save новой версии проходит, старая неактивна."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    object_id = uuid4()

    old = await repo.save(
        _link(
            external_id="SOD-BI-5000",
            payload_version="k1.v1",
            idempotency_key="SOD-BI-5000:k1.v1",
            object_id=object_id,
        )
    )
    await repo.deactivate(old.id)

    new = await repo.save(
        _link(
            external_id="SOD-BI-5000",
            payload_version="k1.v2",
            idempotency_key="SOD-BI-5000:k1.v2",
            object_id=object_id,
        )
    )

    assert new.id != old.id
    assert new.is_active is True
    assert new.payload_version == "k1.v2"

    active = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-5000")
    assert active is not None
    assert active.id == new.id

    rows = (
        await session.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE is_active) "
                "FROM external_id_links WHERE external_id = 'SOD-BI-5000'"
            )
        )
    ).one()
    assert rows[0] == 2
    assert rows[1] == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_external_id_link_supersede(session):
    """Supersede: старая ссылка is_active=False, обе строки истории."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    project_id = await _seed_project(session)

    old = await repo.save(
        _link(
            external_id="SOD-BI-2000",
            payload_version="k1.v1",
            object_id=project_id,
        )
    )

    # Supersede — явная операция: деактивация старой + сохранение новой.
    new = await repo.supersede(
        _link(
            external_id="SOD-BI-2000",
            payload_version="k1.v2",
            object_id=project_id,
        )
    )

    assert new.id != old.id
    assert new.is_active is True
    rows = (
        await session.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE is_active) "
                "FROM external_id_links WHERE external_id = 'SOD-BI-2000'"
            )
        )
    ).one()
    assert rows[0] == 2
    assert rows[1] == 1

    active = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-2000")
    assert active is not None
    assert active.id == new.id
    assert active.payload_version == "k1.v2"


@pytest.mark.asyncio(loop_scope="function")
async def test_external_id_link_no_uuid_export(session):
    """DTO обмена не отдаёт внутренние UUID как идентификаторы обмена."""
    assert "object_id" not in ExternalIdLinkRead.model_fields

    repo = SqlAlchemyExternalIdLinkRepository(session)
    object_id = uuid4()
    saved = await repo.save(
        _link(
            external_id="SOD-BI-3000",
            object_type=ExternalIdObjectType.DELIVERABLE,
            object_id=object_id,
            source=ExternalIdSource.ASSISTANT,
        )
    )

    dto = ExternalIdLinkRead.model_validate(saved)
    payload = dto.model_dump()
    assert "object_id" not in payload
    assert payload["external_id"] == "SOD-BI-3000"
    assert isinstance(payload["external_id"], str)
    assert object_id != payload["external_id"]
    assert str(object_id) not in str(payload)


@pytest.mark.asyncio(loop_scope="function")
async def test_same_key_different_payload_hash_conflict(session):
    """Долг follow-up 5.1 (а): тот же ключ, другой payload_hash — конфликт."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    object_id = uuid4()
    await repo.save(
        _link(
            external_id="SOD-BI-6000",
            idempotency_key="SOD-BI-6000:k1.v1",
            object_id=object_id,
            payload_hash="a" * 64,
        )
    )

    with pytest.raises(ExternalIdLinkConflictError):
        await repo.save(
            _link(
                external_id="SOD-BI-6000",
                idempotency_key="SOD-BI-6000:k1.v1",
                object_id=object_id,
                payload_hash="b" * 64,
            )
        )

    # Идемпотентный повтор с тем же hash — по-прежнему без конфликта.
    same = await repo.save(
        _link(
            external_id="SOD-BI-6000",
            idempotency_key="SOD-BI-6000:k1.v1",
            object_id=object_id,
            payload_hash="a" * 64,
        )
    )
    assert same.external_id == "SOD-BI-6000"


@pytest.mark.asyncio(loop_scope="function")
async def test_supersede_other_object_conflict(session):
    """Долг follow-up 5.1 (б): supersede на другой object_id — отказ."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    first_object = uuid4()
    await repo.save(
        _link(
            external_id="SOD-BI-7000",
            payload_version="k1.v1",
            object_id=first_object,
        )
    )

    with pytest.raises(ExternalIdLinkConflictError):
        await repo.supersede(
            _link(
                external_id="SOD-BI-7000",
                payload_version="k1.v2",
                object_id=uuid4(),
            )
        )

    # Старая ссылка осталась активной — деактивации не было.
    active = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-7000")
    assert active is not None
    assert active.object_id == first_object
    assert active.payload_version == "k1.v1"
    assert active.is_active is True


@pytest.mark.asyncio(loop_scope="function")
async def test_deactivate_returns_bool(session):
    """Долг follow-up 5.1 (в): deactivate сообщает, найдена ли строка."""
    repo = SqlAlchemyExternalIdLinkRepository(session)
    saved = await repo.save(_link(external_id="SOD-BI-8000"))

    assert await repo.deactivate(saved.id) is True
    assert await repo.deactivate(uuid4()) is False

    active = await repo.get_or_none(ExternalIdSource.SOD, "SOD-BI-8000")
    assert active is None
