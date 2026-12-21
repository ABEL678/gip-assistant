"""Интеграционные тесты персистентности LLMCallLog (G-B02, PostgreSQL).

Требуют запущенный PostgreSQL и применённую миграцию `b7c1d2e3f4a5`
(`alembic upgrade head`). Локально исполнителем НЕ запускались (БД
недоступна — см. отчёт). Строки убираются в `finally`.
"""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete

from backend.src.adapters.db.models.llm_call_log import LLMCallLogModel
from backend.src.adapters.db.repositories.llm_call_log_repository import (
    SqlAlchemyLLMCallLogRepository,
)
from backend.src.adapters.db.session import AsyncSessionLocal
from backend.src.bootstrap import persist_llm_call_log
from backend.src.domain.entities.llm_call_log import LLMCallLog
from backend.src.domain.value_objects.enums import (
    LLMCallCostStatus,
    LLMCallStatus,
)


@pytest.mark.asyncio
async def test_llm_call_log_repo_add_get_list():
    """add → get_by_id/list_by_correlation/list_by_project: все поля доходят."""
    project_id = uuid4()
    correlation_id = f"corr-{uuid4().hex}"
    entry = LLMCallLog(
        correlation_id=correlation_id,
        purpose="rfi_prioritization",
        project_id=project_id,
        task_id=uuid4(),
        provider="openai_compatible",
        model="gpt-x",
        classification="green",
        prompt_version="p1",
        skill_version="s1",
        step="step1",
        input_tokens=1000,
        output_tokens=500,
        total_tokens=1500,
        cost_est=Decimal("0.200000"),
        cost_status=LLMCallCostStatus.KNOWN,
        latency_ms=17,
        status=LLMCallStatus.SUCCESS,
        policy="llm_data_security",
        reason_code="allowed_external_allowlisted",
        error_code=None,
    )

    async with AsyncSessionLocal() as session:
        try:
            repo = SqlAlchemyLLMCallLogRepository(session)
            saved = await repo.add(entry)

            assert saved.id == entry.id
            assert saved.created_at is not None

            loaded = await repo.get_by_id(entry.id)
            assert loaded is not None
            assert loaded.correlation_id == correlation_id
            assert loaded.purpose == "rfi_prioritization"
            assert loaded.project_id == project_id
            assert loaded.task_id == entry.task_id
            assert loaded.provider == "openai_compatible"
            assert loaded.model == "gpt-x"
            assert loaded.classification == "green"
            assert loaded.prompt_version == "p1"
            assert loaded.skill_version == "s1"
            assert loaded.step == "step1"
            assert loaded.input_tokens == 1000
            assert loaded.output_tokens == 500
            assert loaded.total_tokens == 1500
            assert loaded.cost_est == Decimal("0.200000")
            assert loaded.cost_status is LLMCallCostStatus.KNOWN
            assert loaded.latency_ms == 17
            assert loaded.status is LLMCallStatus.SUCCESS
            assert loaded.policy == "llm_data_security"
            assert loaded.reason_code == "allowed_external_allowlisted"
            assert loaded.error_code is None

            by_corr = await repo.list_by_correlation(correlation_id)
            assert [e.id for e in by_corr] == [entry.id]

            by_project = await repo.list_by_project(project_id)
            assert entry.id in [e.id for e in by_project]
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_llm_call_log_repo_denied_entry_with_nulls():
    """Отказ светофора: classification может быть NULL, cost unknown, токены NULL."""
    entry = LLMCallLog(
        correlation_id=f"corr-{uuid4().hex}",
        project_id=uuid4(),
        provider="qwen",
        model="qwen-test",
        classification=None,
        status=LLMCallStatus.DENIED,
        policy="llm_data_security",
        reason_code="unknown_classification",
        cost_est=None,
        cost_status=LLMCallCostStatus.UNKNOWN,
        latency_ms=0,
    )

    async with AsyncSessionLocal() as session:
        try:
            repo = SqlAlchemyLLMCallLogRepository(session)
            await repo.add(entry)
            loaded = await repo.get_by_id(entry.id)
            assert loaded is not None
            assert loaded.status is LLMCallStatus.DENIED
            assert loaded.classification is None
            assert loaded.cost_est is None
            assert loaded.cost_status is LLMCallCostStatus.UNKNOWN
            assert loaded.input_tokens is None
            assert loaded.reason_code == "unknown_classification"
        finally:
            await session.rollback()


@pytest.mark.asyncio
async def test_persist_llm_call_log_commits_in_its_own_session():
    """Composition Root recorder пишет в БД отдельной сессией (append-only)."""
    entry = LLMCallLog(
        correlation_id=f"corr-{uuid4().hex}",
        purpose="bootstrap_recorder_check",
        project_id=uuid4(),
        provider="qwen",
        model="qwen-test",
        classification="green",
        status=LLMCallStatus.SUCCESS,
        policy="llm_data_security",
        reason_code="allowed_local",
        cost_status=LLMCallCostStatus.UNKNOWN,
        latency_ms=5,
    )

    await persist_llm_call_log(entry)
    try:
        async with AsyncSessionLocal() as session:
            repo = SqlAlchemyLLMCallLogRepository(session)
            loaded = await repo.get_by_id(entry.id)
            assert loaded is not None
            assert loaded.correlation_id == entry.correlation_id
            assert loaded.status is LLMCallStatus.SUCCESS
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(LLMCallLogModel).where(LLMCallLogModel.id == entry.id)
            )
            await session.commit()
