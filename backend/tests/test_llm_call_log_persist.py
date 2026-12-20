"""Интеграционные тесты журнала вызовов LLM (T16, R1, группа D).

Реальный PostgreSQL (`AsyncSessionLocal`), по образцу
`test_llm_settings_persist.py`. Требуют применённую миграцию
(`alembic upgrade head`). Строки журнала и созданные сущности убираются в
`finally` (FK `SET NULL` сам строки журнала не удаляет).
"""

import dataclasses
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.src.adapters.db.models.llm_call_log import LLMCallLogModel
from backend.src.adapters.db.models.llm_settings import LLMSettingsModel
from backend.src.adapters.db.models.project import Project as ProjectModel
from backend.src.adapters.db.repositories.llm_call_log_repo import (
    SqlAlchemyLLMCallLogRecorder,
    SqlAlchemyLLMCallLogRepository,
)
from backend.src.adapters.db.repositories.llm_settings_repository import (
    SqlAlchemyLLMSettingsRepository,
)
from backend.src.adapters.db.repositories.project_repo import (
    SqlAlchemyProjectRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.adapters.llm.runtime import RuntimeLLMAdapter
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.entities.llm_settings import LLMSettings
from backend.src.domain.entities.project import Project
from backend.src.domain.ports.llm_provider import LLMProviderError, LLMProviderPort
from backend.src.domain.services.llm_routing import LLMRoutingRefusal
from backend.src.domain.value_objects.enums import (
    DataSecurityLevel,
    LLMCallOutcome,
    LLMProvider,
)


class _FakeAdapter(LLMProviderPort):
    def __init__(self, response: str = "ok", error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[str] = []

    async def generate(self, prompt, system_prompt=None, *, project_id) -> str:
        self.calls.append(prompt)
        if self.error is not None:
            raise self.error
        return self.response

    async def health_check(self) -> bool:
        return True


async def _create_project(
    session: AsyncSession,
    level: DataSecurityLevel = DataSecurityLevel.GREEN,
) -> Project:
    return await SqlAlchemyProjectRepository(session).save(
        Project(
            name="LLM Call Log Test",
            code=f"LLMLOG-{uuid4().hex[:8]}",
            data_security_level=level,
        )
    )


async def _activate(
    session: AsyncSession, settings: LLMSettings
) -> tuple[LLMSettings, UUID | None]:
    """Сделать настройку активной; вернуть её и id прежней активной (если была)."""
    repo = SqlAlchemyLLMSettingsRepository(session)
    previous = await repo.get_active()
    if previous is not None:
        previous.is_active = False
        await repo.save(previous)
    saved = await repo.save(settings)
    await session.commit()
    return saved, previous.id if previous is not None else None


async def _cleanup(
    *,
    log_ids: list[UUID],
    project_ids: list[UUID] | None = None,
    settings_ids: list[UUID] | None = None,
    restore_active_id: UUID | None = None,
) -> None:
    async with AsyncSessionLocal() as session:
        if log_ids:
            await session.execute(
                delete(LLMCallLogModel).where(LLMCallLogModel.id.in_(log_ids))
            )
        if settings_ids:
            await session.execute(
                delete(LLMSettingsModel).where(
                    LLMSettingsModel.id.in_(settings_ids)
                )
            )
        if restore_active_id is not None:
            await session.execute(
                update(LLMSettingsModel)
                .where(LLMSettingsModel.id == restore_active_id)
                .values(is_active=True)
            )
        for project_id in project_ids or []:
            await session.execute(
                delete(ProjectModel).where(ProjectModel.id == project_id)
            )
        await session.commit()


def _entry(
    *,
    project_id: UUID | None,
    outcome: LLMCallOutcome = LLMCallOutcome.OK,
    provider: LLMProvider | None = LLMProvider.MOCK,
    model_name: str | None = "mock-1",
    sensitivity: DataSecurityLevel | None = DataSecurityLevel.GREEN,
    reason: str | None = None,
) -> LLMCallLog:
    return LLMCallLog(
        project_id=project_id,
        outcome=outcome,
        provider=provider,
        model_name=model_name,
        sensitivity=sensitivity,
        reason=reason,
    )


# ---------- D1: append + list_page/count ----------


@pytest.mark.asyncio
async def test_d1_append_roundtrip_sorting_filters_and_pagination():
    project_a = None
    project_b = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project_a = await _create_project(session, DataSecurityLevel.YELLOW)
            project_b = await _create_project(session, DataSecurityLevel.GREEN)
            await session.commit()

            repo = SqlAlchemyLLMCallLogRepository(session)
            entries = [
                _entry(
                    project_id=project_a.id,
                    outcome=LLMCallOutcome.OK,
                    provider=LLMProvider.MOCK,
                    model_name="mock-1",
                    sensitivity=DataSecurityLevel.YELLOW,
                ),
                _entry(
                    project_id=project_a.id,
                    outcome=LLMCallOutcome.REFUSED,
                    provider=LLMProvider.OPENAI_COMPATIBLE,
                    model_name="cloud-model",
                    sensitivity=DataSecurityLevel.YELLOW,
                    reason="yellow_external_forbidden",
                ),
                _entry(
                    project_id=project_a.id,
                    outcome=LLMCallOutcome.ERROR,
                    provider=None,
                    model_name=None,
                    sensitivity=DataSecurityLevel.YELLOW,
                    reason="settings_unavailable",
                ),
                _entry(
                    project_id=project_b.id,
                    outcome=LLMCallOutcome.REFUSED,
                    provider=LLMProvider.OPENAI_COMPATIBLE,
                    model_name="cloud-model",
                    sensitivity=DataSecurityLevel.GREEN,
                    reason="red_external_forbidden",
                ),
            ]
            saved = []
            for entry in entries:
                saved.append(await repo.append(entry))
                log_ids.append(entry.id)

            # Детерминированные created_at (append не задаёт время из домена).
            base = datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC)
            for index, entry in enumerate(saved):
                await session.execute(
                    update(LLMCallLogModel)
                    .where(LLMCallLogModel.id == entry.id)
                    .values(
                        created_at=base + timedelta(seconds=index),
                        updated_at=base + timedelta(seconds=index),
                    )
                )
            await session.commit()

            # roundtrip всех 9 полей
            first = saved[0]
            loaded = (
                await session.execute(
                    select(LLMCallLogModel).where(LLMCallLogModel.id == first.id)
                )
            ).scalar_one()
            assert loaded.id == first.id
            assert loaded.project_id == project_a.id
            assert loaded.provider is LLMProvider.MOCK
            assert loaded.model_name == "mock-1"
            assert loaded.sensitivity is DataSecurityLevel.YELLOW
            assert loaded.outcome is LLMCallOutcome.OK
            assert loaded.reason is None
            assert loaded.created_at is not None
            assert loaded.updated_at == loaded.created_at

            refused = saved[1]
            assert refused.outcome is LLMCallOutcome.REFUSED
            assert refused.reason == "yellow_external_forbidden"
            assert refused.provider is LLMProvider.OPENAI_COMPATIBLE
            assert refused.created_at is not None
            assert refused.updated_at == refused.created_at

            # сортировка created_at DESC, id DESC
            page = await repo.list_page(project_id=project_a.id)
            assert [e.id for e in page] == [saved[2].id, saved[1].id, saved[0].id]

            # фильтр outcome
            refused_page = await repo.list_page(outcome=LLMCallOutcome.REFUSED)
            assert {e.id for e in refused_page} == {saved[1].id, saved[3].id}
            # фильтр project_id + outcome (AND)
            both = await repo.list_page(
                project_id=project_a.id, outcome=LLMCallOutcome.REFUSED
            )
            assert [e.id for e in both] == [saved[1].id]
            # оба фильтра дают пусто
            none = await repo.list_page(
                project_id=project_b.id, outcome=LLMCallOutcome.ERROR
            )
            assert none == []

            # limit/offset; total не зависит от limit/offset
            limited = await repo.list_page(
                project_id=project_a.id, limit=1, offset=1
            )
            assert [e.id for e in limited] == [saved[1].id]
            assert await repo.count(project_id=project_a.id) == 3
            assert await repo.count() == 4
            assert await repo.count(outcome=LLMCallOutcome.REFUSED) == 2
            assert (
                await repo.count(
                    project_id=project_a.id, outcome=LLMCallOutcome.REFUSED
                )
                == 1
            )

            # пустой фильтр → [] / 0
            empty_filter = uuid4()
            assert await repo.list_page(project_id=empty_filter) == []
            assert await repo.count(project_id=empty_filter) == 0
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[
                p.id for p in (project_a, project_b) if p is not None
            ],
        )


# ---------- D2: отказ переживает откат транзакции запроса ----------


@pytest.mark.asyncio
async def test_d2_refusal_survives_request_rollback():
    project = None
    settings = None
    previous_active_id = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project = await _create_project(session, DataSecurityLevel.YELLOW)
            settings, previous_active_id = await _activate(
                session,
                LLMSettings(
                    provider=LLMProvider.OPENAI_COMPATIBLE,
                    model_name="cloud-model",
                    base_url="https://cloud.test/v1",
                    is_active=True,
                ),
            )

        key_loader = _AsyncRecorder(return_value="secret-key")
        factory = _FactorySpy()
        runtime = RuntimeLLMAdapter(
            load_active_settings=_AsyncValue(settings),
            load_api_key=key_loader,
            load_project=_AsyncValue(project),
            adapter_factory=factory,
            recorder=SqlAlchemyLLMCallLogRecorder(),
        )

        # Имитация get_db_session: на исключении — rollback транзакции запроса.
        async with AsyncSessionLocal() as session:
            with pytest.raises(LLMRoutingRefusal):
                await runtime.generate("prompt", project_id=project.id)
            await session.rollback()

        key_loader.assert_not_awaited()
        assert factory.calls == 0

        async with AsyncSessionLocal() as session:
            rows = (
                await session.execute(
                    select(LLMCallLogModel).where(
                        LLMCallLogModel.project_id == project.id
                    )
                )
            ).scalars().all()
        assert len(rows) == 1
        row = rows[0]
        log_ids.append(row.id)
        assert row.outcome is LLMCallOutcome.REFUSED
        assert row.reason == "yellow_external_forbidden"
        assert row.provider is LLMProvider.OPENAI_COMPATIBLE
        assert row.sensitivity is DataSecurityLevel.YELLOW
        assert row.model_name == "cloud-model"
        assert row.project_id == project.id
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[project.id] if project is not None else [],
            settings_ids=[settings.id] if settings is not None else [],
            restore_active_id=previous_active_id,
        )


# ---------- D3: ошибка провайдера переживает откат ----------


@pytest.mark.asyncio
async def test_d3_provider_error_survives_request_rollback():
    project = None
    settings = None
    previous_active_id = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project = await _create_project(session, DataSecurityLevel.GREEN)
            settings, previous_active_id = await _activate(
                session,
                LLMSettings(
                    provider=LLMProvider.QWEN,
                    model_name="qwen-model",
                    is_active=True,
                ),
            )

        adapter = _FakeAdapter(error=LLMProviderError("provider boom"))
        runtime = RuntimeLLMAdapter(
            load_active_settings=_AsyncValue(settings),
            load_api_key=_AsyncValue("secret-key"),
            load_project=_AsyncValue(project),
            adapter_factory=lambda _s, _k: adapter,
            recorder=SqlAlchemyLLMCallLogRecorder(),
        )

        async with AsyncSessionLocal() as session:
            with pytest.raises(LLMProviderError, match="provider boom"):
                await runtime.generate("prompt", project_id=project.id)
            await session.rollback()

        async with AsyncSessionLocal() as session:
            rows = (
                await session.execute(
                    select(LLMCallLogModel).where(
                        LLMCallLogModel.project_id == project.id
                    )
                )
            ).scalars().all()
        assert len(rows) == 1
        row = rows[0]
        log_ids.append(row.id)
        assert row.outcome is LLMCallOutcome.ERROR
        assert row.reason == "provider_error"
        assert row.provider is LLMProvider.QWEN
        assert row.model_name == "qwen-model"
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[project.id] if project is not None else [],
            settings_ids=[settings.id] if settings is not None else [],
            restore_active_id=previous_active_id,
        )


# ---------- D4: успех с MOCK: provider="mock" читается из enum ----------


@pytest.mark.asyncio
async def test_d4_success_with_mock_provider_stored_and_read():
    project = None
    settings = None
    previous_active_id = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project = await _create_project(session, DataSecurityLevel.GREEN)
            settings, previous_active_id = await _activate(
                session,
                LLMSettings(
                    provider=LLMProvider.MOCK,
                    model_name="mock-1",
                    is_active=True,
                ),
            )

        runtime = RuntimeLLMAdapter(
            load_active_settings=_AsyncValue(settings),
            load_api_key=_AsyncValue(None),
            load_project=_AsyncValue(project),
            recorder=SqlAlchemyLLMCallLogRecorder(),
        )
        answer = await runtime.generate("ping", project_id=project.id)
        assert answer == "mock:4616533c3b295d8a"

        async with AsyncSessionLocal() as session:
            repo = SqlAlchemyLLMCallLogRepository(session)
            page = await repo.list_page(project_id=project.id)
        assert len(page) == 1
        entry = page[0]
        log_ids.append(entry.id)
        assert entry.outcome is LLMCallOutcome.OK
        assert entry.reason is None
        assert entry.provider is LLMProvider.MOCK
        assert entry.model_name == "mock-1"
        assert entry.sensitivity is DataSecurityLevel.GREEN
        assert entry.project_id == project.id
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[project.id] if project is not None else [],
            settings_ids=[settings.id] if settings is not None else [],
            restore_active_id=previous_active_id,
        )


# ---------- D5: metadata-only, структура ----------


def test_d5_table_columns_metadata_only():
    columns = set(LLMCallLogModel.__table__.columns.keys())
    assert columns == {
        "id",
        "project_id",
        "provider",
        "model_name",
        "sensitivity",
        "outcome",
        "reason",
        "created_at",
        "updated_at",
    }
    for forbidden in (
        "prompt",
        "system_prompt",
        "response",
        "answer",
        "content",
        "api_key",
        "api_key_encrypted",
        "api_key_last4",
        "params",
        "request_body",
        "response_body",
    ):
        assert forbidden not in columns

    indexes = {index.name for index in LLMCallLogModel.__table__.indexes}
    assert indexes == {
        "idx_llm_call_log_created_at",
        "idx_llm_call_log_project_created",
        "idx_llm_call_log_outcome_created",
    }
    project_fk = next(iter(LLMCallLogModel.__table__.foreign_keys))
    assert project_fk.ondelete == "SET NULL"
    assert LLMCallLogModel.__table__.columns["reason"].nullable is True
    assert LLMCallLogModel.__table__.columns["outcome"].nullable is False


# ---------- D6: metadata-only, поведение ----------


@pytest.mark.asyncio
async def test_d6_no_prompt_or_response_texts_in_db_or_logs(caplog):
    project = None
    settings = None
    previous_active_id = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project = await _create_project(session, DataSecurityLevel.GREEN)
            settings, previous_active_id = await _activate(
                session,
                LLMSettings(
                    provider=LLMProvider.QWEN,
                    model_name="qwen-model",
                    is_active=True,
                ),
            )

        runtime = RuntimeLLMAdapter(
            load_active_settings=_AsyncValue(settings),
            load_api_key=_AsyncValue("secret-key"),
            load_project=_AsyncValue(project),
            adapter_factory=lambda _s, _k: _FakeAdapter("SECRET_ANSWER_SENTINEL"),
            recorder=SqlAlchemyLLMCallLogRecorder(),
        )
        with caplog.at_level(logging.DEBUG):
            answer = await runtime.generate(
                "SECRET_PROMPT_SENTINEL",
                "SECRET_SYSTEM_SENTINEL",
                project_id=project.id,
            )
        assert answer == "SECRET_ANSWER_SENTINEL"

        sentinels = (
            "SECRET_PROMPT_SENTINEL",
            "SECRET_SYSTEM_SENTINEL",
            "SECRET_ANSWER_SENTINEL",
        )
        async with AsyncSessionLocal() as session:
            row = (
                await session.execute(
                    select(LLMCallLogModel).where(
                        LLMCallLogModel.project_id == project.id
                    )
                )
            ).scalar_one()
            log_ids.append(row.id)
            rendered_row = repr(row.__dict__)
            rendered_model = str(row)
        assert "SECRET_PROMPT_SENTINEL" not in rendered_row
        assert "SECRET_ANSWER_SENTINEL" not in rendered_model
        assert "SECRET_PROMPT_SENTINEL" not in rendered_model

        domain_entry = LLMCallLog(
            id=row.id,
            project_id=row.project_id,
            provider=row.provider,
            model_name=row.model_name,
            sensitivity=row.sensitivity,
            outcome=row.outcome,
            reason=row.reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        rendered_domain = repr(dataclasses.astuple(domain_entry)) + str(domain_entry)
        for sentinel in sentinels:
            assert sentinel not in rendered_domain
        logged = " ".join(caplog.messages)
        for sentinel in sentinels:
            assert sentinel not in logged
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[project.id] if project is not None else [],
            settings_ids=[settings.id] if settings is not None else [],
            restore_active_id=previous_active_id,
        )


# ---------- D7: FK ON DELETE SET NULL ----------


@pytest.mark.asyncio
async def test_d7_project_delete_sets_null_and_keeps_log_row():
    project = None
    log_ids: list[UUID] = []
    try:
        async with AsyncSessionLocal() as session:
            project = await _create_project(session, DataSecurityLevel.YELLOW)
            await session.commit()
            entry = _entry(
                project_id=project.id,
                outcome=LLMCallOutcome.REFUSED,
                provider=LLMProvider.OPENAI_COMPATIBLE,
                model_name="cloud-model",
                sensitivity=DataSecurityLevel.YELLOW,
                reason="yellow_external_forbidden",
            )
            await SqlAlchemyLLMCallLogRepository(session).append(entry)
            await session.commit()
            log_ids.append(entry.id)
            project_id_value = project.id

        async with AsyncSessionLocal() as session:
            await SqlAlchemyProjectRepository(session).delete(project_id_value)
            await session.commit()

        async with AsyncSessionLocal() as session:
            row = (
                await session.execute(
                    select(LLMCallLogModel).where(LLMCallLogModel.id == entry.id)
                )
            ).scalar_one_or_none()
        assert row is not None
        assert row.project_id is None
        assert row.provider is LLMProvider.OPENAI_COMPATIBLE
        assert row.model_name == "cloud-model"
        assert row.sensitivity is DataSecurityLevel.YELLOW
        assert row.outcome is LLMCallOutcome.REFUSED
        assert row.reason == "yellow_external_forbidden"
    finally:
        await _cleanup(
            log_ids=log_ids,
            project_ids=[project.id] if project is not None else [],
        )


# ---------- D8: reason для ok ----------


@pytest.mark.asyncio
async def test_d8_ok_reason_is_null_in_db():
    async with AsyncSessionLocal() as session:
        repo = SqlAlchemyLLMCallLogRepository(session)
        entry = _entry(project_id=None, outcome=LLMCallOutcome.OK, reason=None)
        await repo.append(entry)
        await session.commit()
    try:
        async with AsyncSessionLocal() as session:
            row = (
                await session.execute(
                    select(LLMCallLogModel).where(LLMCallLogModel.id == entry.id)
                )
            ).scalar_one()
        assert row.outcome is LLMCallOutcome.OK
        assert row.reason is None
    finally:
        await _cleanup(log_ids=[entry.id])


# ---------- helpers for runtime loaders ----------


class _AsyncValue:
    def __init__(self, value) -> None:
        self._value = value

    async def __call__(self, *_args):
        return self._value


class _AsyncRecorder:
    """AsyncMock-подобный загрузчик: запоминает вызовы, возвращает значение."""

    def __init__(self, *, return_value=None) -> None:
        self._return_value = return_value
        self.awaited = 0

    async def __call__(self, *_args):
        self.awaited += 1
        return self._return_value

    def assert_not_awaited(self) -> None:
        assert self.awaited == 0


class _FactorySpy:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, settings, api_key):
        self.calls += 1
        raise AssertionError("factory must not be called for a refused call")
